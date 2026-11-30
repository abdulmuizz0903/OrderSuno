"""Smart-mode order reducer: Gemini with structured JSON output (plan 3.7).

Input: the customer's current lines, their new utterance, the last 3
operator lines with how long ago they were said, and the menu with aliases.
Output: the FULL updated line list, validated by Pydantic. The server then
re-checks every menu id and computes every price; the model never does
arithmetic.
"""

from __future__ import annotations

import json
import logging
from difflib import SequenceMatcher

from pydantic import BaseModel

from ..config import settings
from ..models import Menu, OperatorLine, OrderLine, PerUnitModifier
from .text import tokens

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You turn one customer's speech at a busy Indian food counter into their order, using only the menu below.

Customers speak Hinglish, Hindi, Bengali or English, often mixed, and the transcript may mix Roman and Devanagari or Bengali script. Transcripts come from speech recognition, so expect misspellings ("koffi" is coffee, "samose" is samosa).

Number words: ek/one = 1, do/dui/two = 2, teen/tin/three = 3, char/chaar/four = 4, paanch/five = 5, chhe/chhoy = 6, saat = 7, aath/aat = 8, nau/noy = 9, das/dosh = 10, aadha/half = 0.5, dedh = 1.5, dhai = 2.5, pav/quarter = 0.25. "do" after an item usually means "give" ("chai do" is one chai). Weights are in the item's menu unit: "aadha kilo cheeni" is 0.5 of a kg item; "250 gram" of a kg item is 0.25.

Rules:
- Return the customer's FULL updated order, every line, not just the change.
- Keep the "id" of every existing line you keep. Use null for a new line.
- The latest quantity wins: "nahi nahi, teen chai kar do" sets chai to 3. Only "ek aur" / "one more" adds to a quantity.
- "cancel", "rehne do", "nahi chahiye", "hatao", "mat do" remove the item they refer to. With no item named, they refer to the item mentioned last.
- When some units of a line differ, use per_unit_modifiers: "teen chai, ek mein cheeni kam" is quantity 3 with per_unit_modifiers [{"count": 1, "modifiers": ["cheeni kam"]}]. "do coffee" then "ek coffee bina cheeni" is quantity 2 with one unit "bina cheeni".
- If the operator just asked about an item ("Maggi spicy chalega?") and the customer answers yes or no, edit the item the question was about. "haan" adds what was asked; "haan, par kam spicy" adds "kam spicy" instead; "nahi" changes nothing.
- Modifiers are short lowercase phrases. Prefer the menu's own modifier names; "cheeni ke bina" is "bina cheeni".
- Never invent items. Anything that is not clearly on the menu gets menu_item_id null, heard_as as heard, and confidence below 0.75. If it sounds like a menu item, put that item's name in suggestion.
- confidence is how sure you are about the line, 0 to 1. Use at least 0.9 only when the item and quantity are both clear.
- heard_as is the customer's own word for the item.
- language is one of: hinglish, hindi, bengali, english.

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
) -> tuple[list[OrderLine], str]:
    """Full updated lines plus the detected language. Raises on any failure;
    the caller falls back to the rule reducer."""
    global _thinking_supported
    from google.genai import errors, types

    current = [{"id": l.id, "menu_item_id": l.menu_item_id, "heard_as": l.heard_as, "quantity": l.quantity,
                "modifiers": l.modifiers, "per_unit_modifiers": [p.model_dump() for p in l.per_unit_modifiers]}
               for l in lines]
    recent_ops = [{"text": op.text, "seconds_ago": round(now - op.at, 1)} for op in operator_lines[-3:]]
    user = json.dumps({"current_order": current, "operator_recent": recent_ops, "customer_said": utterance},
                      ensure_ascii=False)

    def config(with_thinking: bool) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT + _menu_json(menu),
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
    return _to_lines(result, lines, menu), result.language


def _sounds_like(heard: str, item) -> bool:
    heard_key = " ".join(tokens(heard)).replace(",", "").strip()
    for alias in [item.name, *item.aliases]:
        alias_key = " ".join(tokens(alias)).replace(",", "").strip()
        if heard_key and alias_key and SequenceMatcher(None, heard_key, alias_key).ratio() >= 0.6:
            return True
    return False


def _to_lines(result: LlmOrder, previous: list[OrderLine], menu: Menu) -> list[OrderLine]:
    """Validate the model's lines against the menu and keep line ids stable."""
    known_ids = {l.id for l in previous}
    nums = [int(l.id[1:]) for l in previous if l.id[1:].isdigit()]
    next_id = max(nums, default=0) + 1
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
