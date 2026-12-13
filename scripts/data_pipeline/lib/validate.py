"""Deterministic checks on generated conversations, before any verification call.

A conversation is a list of turns. Each turn has `operator_recent`,
`customer_said`, `scenario` and `order_after` (the full order after the turn,
with explicit line ids: kept lines keep theirs, new lines take the next
number from a per-order counter that never goes back).

`check_conversation` walks the turns in order and returns the valid prefix
plus the first failure. Turns after a failure depend on a state we no longer
trust, so they are dropped with it.

The same rules as the server's post-processing (server/app/reducer/llm.py
`_to_lines`) are enforced here, so the model never learns output the server
would rewrite: quantity > 0, lowercase modifiers, 0 < count < quantity,
suggestions that sound like what was heard.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from pydantic import ValidationError

from .schema import (LANGUAGE_SCRIPT, LANGUAGES, OperatorUtterance, ReducerLine, ReducerOrder, ShopMenu,
                     has_indic, script_counts)

OFF_MENU_MAX = 0.6
MATCHED_MIN = 0.75
SCENARIO_NON_ORDER = {"non_order_turn"}


class Invalid(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- server mirrors

_ROMAN = None


def _tokens(text: str) -> str:
    """Roman sound key, like the server's: Indic script is transliterated first."""
    global _ROMAN
    if _ROMAN is None:
        from .translit import Transliterator
        _ROMAN = Transliterator(0, spread=False)
    text = unicodedata.normalize("NFC", _ROMAN.text(text).lower())
    return " ".join(re.findall(r"\w+", text))


def sounds_like(heard: str, item) -> bool:
    """Server's `_sounds_like`: fuzzy >= 0.6 against the item's name or any alias,
    after turning every script into rough Roman."""
    heard_key = _tokens(heard)
    for alias in [item.name, *item.aliases]:
        key = _tokens(alias)
        if heard_key and key and SequenceMatcher(None, heard_key, key).ratio() >= 0.6:
            return True
    return False


SCRIPT_DEFAULT = {"devanagari": "hindi", "bengali": "bengali"}


def normalize_language(order: ReducerOrder, said: str, conv_language: str | None) -> str | None:
    """The label follows the script, as the server's detect_language does: no Indic script
    is english; a shared script keeps the model's or the conversation's language when it
    fits, else the script's main language (Devanagari: hindi, Bengali script: bengali)."""
    allowed = expected_languages(said)
    if order.language in allowed:
        return None
    if conv_language in allowed:
        new = conv_language
    elif len(allowed) == 1:
        new = next(iter(allowed))
    else:
        dominant = max(script_counts(said), key=script_counts(said).get)
        new = SCRIPT_DEFAULT.get(dominant, sorted(allowed)[0])
    old, order.language = order.language, new
    return f"language:{old}->{new}"


def normalize_order(order: ReducerOrder, menu: ShopMenu) -> list[str]:
    """Rewrite what the server would rewrite anyway (server/app/reducer/llm.py `_to_lines`),
    so a fixable detail does not throw away the rest of a conversation:
    - a suggestion in the wrong case becomes the menu's exact name;
    - a suggestion that does not sound like heard_as, or names no menu item, becomes null;
    - a suggestion on a matched line becomes null;
    - modifiers are stripped and lowercased.
    Returns what was changed."""
    fixes = []
    for line in order.lines:
        line.modifiers = [m.strip().lower() for m in line.modifiers if m.strip()]
        for pu in line.per_unit_modifiers:
            pu.modifiers = [m.strip().lower() for m in pu.modifiers if m.strip()]
        if line.suggestion is None:
            continue
        if line.menu_item_id is not None:
            fixes.append("suggestion_on_matched")
            line.suggestion = None
            continue
        item = menu.by_name(line.suggestion)
        if item is None or not sounds_like(line.heard_as, item):
            fixes.append("suggestion_dropped")
            line.suggestion = None
        elif item.name != line.suggestion:
            fixes.append("suggestion_case")
            line.suggestion = item.name
    return fixes


def line_num(line_id: str | None) -> int | None:
    if line_id and re.fullmatch(r"l\d+", line_id):
        return int(line_id[1:])
    return None


# ---------------------------------------------------------------- language

def expected_languages(text: str) -> set[str]:
    """Languages whose script matches the transcript. No Indic script → english only."""
    counts = script_counts(text)
    if not counts:
        return {"english"}
    dominant = max(counts, key=counts.get)
    return {lang for lang, script in LANGUAGE_SCRIPT.items() if script == dominant}


def normalize_utterance(text: str) -> str:
    text = unicodedata.normalize("NFC", text.lower())
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def dedup_key(customer_said: str, operator_recent: list[dict]) -> str:
    """A turn is a duplicate if the customer said the same thing in reply to the same
    last operator line. Bare "haan" after different questions are different samples."""
    last_op = normalize_utterance(operator_recent[-1]["text"]) if operator_recent else ""
    return normalize_utterance(customer_said) + " || " + last_op


# ---------------------------------------------------------------- checks

def check_order(order: ReducerOrder, menu: ShopMenu, customer_said: str) -> None:
    if order.language not in LANGUAGES:
        raise Invalid("language_unknown", order.language)
    allowed = expected_languages(customer_said)
    if order.language not in allowed:
        raise Invalid("language_script", f"{order.language!r} for text in {sorted(allowed)}")
    if order.language == "english" and has_indic(customer_said):
        raise Invalid("language_script", "english with Indic characters")
    for line in order.lines:
        item = menu.get(line.menu_item_id)
        if line.menu_item_id is not None and item is None:
            raise Invalid("unknown_item", line.menu_item_id)
        if not line.heard_as.strip():
            raise Invalid("empty_heard_as", str(line.id))
        if line.quantity <= 0:
            raise Invalid("quantity", f"{line.id}: {line.quantity}")
        # Weights are in the menu unit: 2 of a gram item is 2 grams, 30 of a kg item is 30 kg.
        if item is not None and item.unit == "gram" and line.quantity < 10:
            raise Invalid("weight_implausible", f"{line.id}: {line.quantity} gram of {item.id}")
        if item is not None and item.unit == "kg" and line.quantity > 25:
            raise Invalid("weight_implausible", f"{line.id}: {line.quantity} kg of {item.id}")
        if not 0 <= line.confidence <= 1:
            raise Invalid("confidence_range", f"{line.id}: {line.confidence}")
        if item is None and line.confidence > OFF_MENU_MAX:
            raise Invalid("confidence_off_menu", f"{line.id}: {line.confidence} > {OFF_MENU_MAX}")
        if item is not None and line.confidence < MATCHED_MIN:
            raise Invalid("confidence_matched", f"{line.id}: {line.confidence} < {MATCHED_MIN}")
        if line.suggestion is not None:
            if item is not None:
                raise Invalid("suggestion_on_matched", f"{line.id}: {line.suggestion}")
            sugg = menu.by_name(line.suggestion)
            if sugg is None or sugg.name != line.suggestion:
                raise Invalid("suggestion_not_menu_name", f"{line.id}: {line.suggestion!r}")
            if not sounds_like(line.heard_as, sugg):
                raise Invalid("suggestion_not_soundalike", f"{line.heard_as!r} -> {line.suggestion!r}")
        mods = line.modifiers
        if any(m != m.strip().lower() or not m.strip() for m in mods):
            raise Invalid("modifier_case", f"{line.id}: {mods}")
        if len(set(mods)) != len(mods):
            raise Invalid("modifier_dup", f"{line.id}: {mods}")
        total = 0.0
        for pu in line.per_unit_modifiers:
            if not 0 < pu.count < line.quantity:
                raise Invalid("per_unit_count", f"{line.id}: count {pu.count} vs quantity {line.quantity}")
            if not pu.modifiers or any(m != m.strip().lower() or not m.strip() for m in pu.modifiers):
                raise Invalid("per_unit_modifiers", f"{line.id}: {pu.modifiers}")
            if not set(mods).isdisjoint(pu.modifiers):
                raise Invalid("per_unit_overlap", f"{line.id}: {set(mods) & set(pu.modifiers)}")
            total += pu.count
        if line.per_unit_modifiers and total > line.quantity:
            raise Invalid("per_unit_total", f"{line.id}: counts {total} > quantity {line.quantity}")


def check_conversation(conv: dict, menu: ShopMenu, conv_language: str | None = None
                       ) -> tuple[list[dict], Invalid | None]:
    """(valid turns, first failure). Valid turns gain `current_order` and a
    `target` (the training output, with new line ids set to null)."""
    turns = conv.get("turns")
    if not isinstance(turns, list) or not turns:
        return [], Invalid("no_turns", "conversation has no turns")
    prev: list[ReducerLine] = []
    max_used = 0  # highest line number ever issued in this order
    valid: list[dict] = []
    for idx, raw in enumerate(turns):
        try:
            if not isinstance(raw, dict):
                raise Invalid("turn_shape", f"turn {idx} is not an object")
            said = raw.get("customer_said")
            if not isinstance(said, str) or not said.strip():
                raise Invalid("customer_said", f"turn {idx} has no customer_said")
            try:
                ops = [OperatorUtterance.model_validate(o).model_dump() for o in raw.get("operator_recent") or []]
                order = ReducerOrder.model_validate(raw.get("order_after"))
            except ValidationError as exc:
                raise Invalid("schema", f"turn {idx}: {exc.errors()[0]['loc']} {exc.errors()[0]['msg']}")
            if len(ops) > 3:
                raise Invalid("operator_recent_len", f"turn {idx}: {len(ops)} > 3")
            if any(o["seconds_ago"] < 0 for o in ops):
                raise Invalid("operator_recent_time", f"turn {idx}: negative seconds_ago")
            if [o["seconds_ago"] for o in ops] != sorted((o["seconds_ago"] for o in ops), reverse=True):
                raise Invalid("operator_recent_order", f"turn {idx}: must be oldest first")
            fixes = normalize_order(order, menu)
            lang_fix = normalize_language(order, said, conv_language)
            if lang_fix:
                fixes.append(lang_fix)
            check_order(order, menu, said)

            # Line ids: kept lines keep theirs; new lines continue the counter.
            prev_ids = {l.id for l in prev}
            ids = [l.id for l in order.lines]
            if any(i is None for i in ids):
                raise Invalid("line_id_missing", f"turn {idx}: every line needs an id in generation")
            if len(set(ids)) != len(ids):
                raise Invalid("line_id_dup", f"turn {idx}: {ids}")
            expected_next = max_used + 1
            for line in order.lines:
                if line.id in prev_ids:
                    continue
                num = line_num(line.id)
                if num is None:
                    raise Invalid("line_id_format", f"turn {idx}: {line.id!r}")
                if num != expected_next:
                    reason = "reused" if num <= max_used else "skipped"
                    raise Invalid("line_id_" + reason, f"turn {idx}: {line.id} (next new id is l{expected_next})")
                expected_next += 1
            scenario = str(raw.get("scenario") or "")
            if scenario in SCENARIO_NON_ORDER:
                before = [l.model_dump() for l in prev]
                after = [l.model_dump() for l in order.lines]
                if before != after:
                    raise Invalid("non_order_changed", f"turn {idx}: lines changed on a non-order turn")

            target = order.model_copy(deep=True)
            for line in target.lines:
                if line.id not in prev_ids:
                    line.id = None  # the server numbers new lines; the model emits null
            valid.append({
                "turn_index": idx,
                "scenario": scenario,
                "operator_recent": ops,
                "customer_said": said.strip(),
                "current_order": [l.model_dump() for l in prev],
                "next_new_line_id": f"l{max_used + 1}",
                "order_after": order.model_dump(),
                "target": target.model_dump(),
                "normalized": fixes,
            })
            max_used = expected_next - 1
            prev = order.lines
        except Invalid as exc:
            return valid, exc
    return valid, None
