"""Smart-mode order reducer: Gemini with structured JSON output.

Input: the customer's current lines, their new utterance, the last 3
operator lines with how long ago they were said, and the menu with aliases.
Output: the FULL updated line list, validated by Pydantic. The server then
re-checks every menu id and computes every price; the model never does
arithmetic.
"""

from __future__ import annotations

import json
import logging
import re
from difflib import SequenceMatcher

from pydantic import BaseModel

from ..config import settings
from ..models import Menu, OperatorLine, OrderLine, PerUnitModifier
from .ids import first_free_line_id
from .text import tokens

log = logging.getLogger(__name__)

# Byte-identical to scripts/data_pipeline/lib/reducer_format.py, so the fine-tuned
# model sees at serving time exactly the prompt it was trained on.
REDUCER_SYSTEM_PROMPT = """You turn one customer's speech at a busy Indian food counter into their order, using only the menu below.

Customers speak Hindi, Bengali, Marathi, Tamil, Telugu, Kannada, Malayalam, Gujarati, Punjabi, Odia, Assamese, Urdu or English, usually mixed with English words. Transcripts come from speech recognition: Indic words in their own script, English words in lowercase Roman, quantities mostly as digits; sometimes the whole transcript is in Roman letters. Expect misspellings ("koffi" is coffee, "samose" is samosa).

Number words in any language count: ek/ondru/okati/ondu/onnu/ekta = 1, do/dui/rendu/eradu/randu/be = 2, teen/tin/moonu/mudu = 3, aadha/half/ardha = 0.5, dedh/ondrara = 1.5, dhai = 2.5, pav/quarter = 0.25. A word like "do" or "kodu" after an item usually means "give" ("chai do" is one chai). Weights are in the item's menu unit: "aadha kilo cheeni" is 0.5 of a kg item; "250 gram" of a kg item is 0.25; "half kilo" of a gram item is 500.

Rules:
- Return the customer's FULL updated order, every line, not just the change.
- Keep the "id" of every existing line you keep. Use null for a new line.
- The latest quantity wins: "nahi nahi, teen chai kar do" sets chai to 3. Only "ek aur" / "innoru" / "one more" adds to a quantity.
- "cancel", "rehne do", "nahi chahiye", "venda", "vendam", "lagbe na" remove the item they refer to. With no item named, they refer to the item mentioned last. "sab cancel" / "ellam venda" removes every line.
- When some units of a line differ, use per_unit_modifiers: "teen chai, ek mein cheeni kam" is quantity 3 with per_unit_modifiers [{"count": 1, "modifiers": ["cheeni kam"]}]. The count is always less than the quantity; a modifier for every unit goes in modifiers.
- If the operator just asked about an item ("Maggi spicy chalega?", "dosa crispy venuma?") and the customer answers yes or no, edit the item the question was about. "haan" adds what was asked; "haan, par kam spicy" adds "kam spicy" instead; "nahi" changes nothing. Ignore operator lines from long ago or that the customer is not answering.
- Words that repeat the operator's own question are the operator's voice leaking in, not the customer's order.
- If the customer says nothing that changes the order (a question, small talk, talking to someone else), return the lines unchanged.
- Modifiers are short lowercase phrases. Prefer the menu's own modifier names; "cheeni ke bina" is "bina cheeni".
- Never invent items. Anything that is not clearly on the menu gets menu_item_id null, heard_as as heard, and confidence 0.6 or lower. If it sounds like a menu item, put that item's exact menu name in suggestion; otherwise suggestion is null.
- confidence is how sure you are about the line, 0 to 1. A menu item gets at least 0.75, and at least 0.9 only when the item and quantity are both clear.
- heard_as is the customer's own word for the item.
- language is the customer's language: one of hindi, bengali, marathi, tamil, telugu, kannada, malayalam, gujarati, punjabi, odia, assamese, urdu, english. Use english when the transcript has no Indic script.

MENU (JSON):
"""


class LlmLine(BaseModel):
    id: str | None
    menu_item_id: str | None
    heard_as: str
    quantity: float
    modifiers: list[str]
    per_unit_modifiers: list[PerUnitModifier]
    confidence: float
    suggestion: str | None


class LlmOrder(BaseModel):
    lines: list[LlmLine]
    language: str


_client = None
_client_key = ""
_thinking_supported = True


def _get_client():
    global _client, _client_key
    if _client is None or _client_key != settings.gemini_api_key:
        from google import genai

        _client = genai.Client(api_key=settings.gemini_api_key)
        _client_key = settings.gemini_api_key
    return _client


def _menu_json(menu: Menu) -> str:
    items = [{"id": i.id, "name": i.name, "aliases": i.aliases, "unit": i.unit, "modifiers": i.modifiers}
             for i in menu.items]
    return json.dumps(items, ensure_ascii=False)


async def reduce_llm(
    lines: list[OrderLine],
    utterance: str,
    operator_lines: list[OperatorLine],
    menu: Menu,
    now: float,
    next_line_id: int | None = None,
) -> tuple[list[OrderLine], str]:
    """Full updated lines plus the detected language. Raises on any failure;
    the caller falls back to the rule reducer. New lines (id null from the
    model) are numbered from `next_line_id`, the order's counter, so a
    removed line's id is never handed out again.

    The same system prompt, menu JSON and user message go to either backend:
    Gemini, or a local OpenAI-compatible server (vLLM) running Gemma 4 E2B.
    The fine-tuning data is built in exactly this format."""
    current = [{"id": l.id, "menu_item_id": l.menu_item_id, "heard_as": l.heard_as, "quantity": l.quantity,
                "modifiers": l.modifiers, "per_unit_modifiers": [p.model_dump() for p in l.per_unit_modifiers]}
               for l in lines]
    recent_ops = [{"text": op.text, "seconds_ago": round(now - op.at, 1)} for op in operator_lines[-3:]]
    user = json.dumps({"current_order": current, "operator_recent": recent_ops, "customer_said": utterance},
                      ensure_ascii=False)
    system = REDUCER_SYSTEM_PROMPT + _menu_json(menu)
    if settings.reducer_backend == "local":
        result = await _reduce_local(system, user)
    else:
        result = await _reduce_gemini(system, user)
    return _to_lines(result, lines, menu, next_line_id), result.language


async def _reduce_gemini(system: str, user: str) -> LlmOrder:
    global _thinking_supported
    from google.genai import errors, types

    def config(with_thinking: bool) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=LlmOrder,  # Gemini constrains its output to this shape
            temperature=0,
            max_output_tokens=2000,
            # A short extraction: minimal thinking keeps it inside the latency budget.
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
            if with_thinking else None,
        )

    client = _get_client()
    try:
        response = await client.aio.models.generate_content(
            model=settings.gemini_model, contents=user, config=config(_thinking_supported))
    except errors.ClientError as exc:
        if not _thinking_supported or "think" not in str(exc).lower():
            raise
        log.warning("Model rejected thinking_level=minimal; retrying with its default")
        _thinking_supported = False
        response = await client.aio.models.generate_content(
            model=settings.gemini_model, contents=user, config=config(False))

    result = response.parsed if isinstance(response.parsed, LlmOrder) else None
    if result is None:
        if not response.text:
            reason = response.candidates[0].finish_reason if response.candidates else "no candidates"
            raise RuntimeError(f"Reducer returned no order ({reason})")
        result = LlmOrder.model_validate_json(response.text)
    return result


# ---------------------------------------------------------------- local server

_local_client = None
_local_client_key: tuple = ()
_local_schema_supported = True


def _get_local_client():
    """One pooled HTTP client per base URL and key: a warm connection saves ~50 ms a turn."""
    global _local_client, _local_client_key
    import httpx

    key = (settings.local_llm_base_url, settings.local_llm_api_key)
    if _local_client is None or _local_client_key != key:
        headers = {"Authorization": f"Bearer {settings.local_llm_api_key}"} if settings.local_llm_api_key else {}
        _local_client = httpx.AsyncClient(base_url=settings.local_llm_base_url.rstrip("/") + "/",
                                          headers=headers, timeout=settings.local_llm_timeout_s)
        _local_client_key = key
    return _local_client


def _local_body(system: str, user: str, with_schema: bool) -> dict:
    body = {
        "model": settings.local_llm_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        # A full slip is ~60 tokens a line; 800 covers 12+ lines and caps a runaway answer.
        "max_tokens": 800,
        # Gemma 4 thinks by default; the fine-tune is trained without it, and the
        # counter's latency budget has no room for it.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if with_schema:
        # vLLM (and llama.cpp, LM Studio, Ollama) constrain decoding to this schema,
        # so even the untuned base model cannot return malformed JSON.
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "order", "schema": LlmOrder.model_json_schema(), "strict": True}}
    else:
        body["response_format"] = {"type": "json_object"}
    return body


def _parse_local(text: str) -> LlmOrder:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    if start < 0:
        raise RuntimeError(f"Local reducer returned no JSON: {text[:120]!r}")
    return LlmOrder.model_validate(json.JSONDecoder().raw_decode(text[start:])[0])


async def _reduce_local(system: str, user: str) -> LlmOrder:
    global _local_schema_supported
    client = _get_local_client()
    response = await client.post("chat/completions", json=_local_body(system, user, _local_schema_supported))
    if response.status_code == 400 and _local_schema_supported and "schema" in response.text.lower():
        log.warning("Local server rejected json_schema output; falling back to json_object")
        _local_schema_supported = False
        response = await client.post("chat/completions", json=_local_body(system, user, False))
    if response.status_code >= 400:
        raise RuntimeError(f"Local reducer HTTP {response.status_code}: {response.text[:200]}")
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("Local reducer ran out of tokens before finishing the order")
    return _parse_local(choice["message"].get("content") or "")


def _sounds_like(heard: str, item) -> bool:
    heard_key = " ".join(tokens(heard)).replace(",", "").strip()
    for alias in [item.name, *item.aliases]:
        alias_key = " ".join(tokens(alias)).replace(",", "").strip()
        if heard_key and alias_key and SequenceMatcher(None, heard_key, alias_key).ratio() >= 0.6:
            return True
    return False


def _to_lines(result: LlmOrder, previous: list[OrderLine], menu: Menu,
              next_line_id: int | None = None) -> list[OrderLine]:
    """Validate the model's lines against the menu and keep line ids stable."""
    known_ids = {l.id for l in previous}
    next_id = first_free_line_id(previous, next_line_id)
    out: list[OrderLine] = []
    used: set[str] = set()
    for raw in result.lines:
        if raw.quantity <= 0:
            continue
        item = menu.get(raw.menu_item_id)
        confidence = min(max(raw.confidence, 0.0), 1.0)
        suggested = menu.by_name(raw.suggestion)
        # Keep a suggestion only if it sounds like what was heard: "samoosa" → Samosa
        # yes, "silver" → Chai no. A flagged line is priced as its suggestion.
        if suggested and not _sounds_like(raw.heard_as, suggested):
            suggested = None
        suggestion = suggested.name if suggested else None  # the menu's spelling: "Samosa", not "samosa"
        if raw.menu_item_id and not item:
            confidence = min(confidence, 0.5)  # model named an id we don't sell
        line_id = raw.id if raw.id in known_ids and raw.id not in used else None
        if line_id is None:
            line_id = f"l{next_id}"
            next_id += 1
        used.add(line_id)
        out.append(OrderLine(
            id=line_id,
            menu_item_id=item.id if item else None,
            name=item.name if item else raw.heard_as,
            unit=item.unit if item else "piece",
            heard_as=raw.heard_as,
            quantity=round(raw.quantity, 3),
            modifiers=[m.strip().lower() for m in raw.modifiers if m.strip()],
            per_unit_modifiers=[p for p in raw.per_unit_modifiers if 0 < p.count < raw.quantity and p.modifiers],
            confidence=round(confidence, 2),
            suggestion=None if item else suggestion,
        ))
    return out
