"""Prompt A (menus), Prompt B (conversations) and Prompt C (blind verification)."""

from __future__ import annotations

import json

from .schema import UNITS, ShopMenu
from .taxonomy import ADDRESS_WORDS, NOISE_LEVELS, RULES, SCENARIOS

_RULES_TEXT = "\n".join(f"R{i}. {r}" for i, r in enumerate(RULES, 1))
_SCENARIOS_TEXT = "\n".join(f"- {k}: {v}" for k, v in SCENARIOS.items())
_NOISE_TEXT = "\n".join(f"- {k}: {v}" for k, v in NOISE_LEVELS.items())

_LINE_SCHEMA = ('{"id": "l1", "menu_item_id": "<menu id or null>", "heard_as": "<customer\'s word>", '
                '"quantity": 2, "modifiers": ["<lowercase>"], "per_unit_modifiers": [{"count": 1, '
                '"modifiers": ["<lowercase>"]}], "confidence": 0.95, "suggestion": null}')


def compact_menu(menu: ShopMenu, *, prices: bool = False) -> list[dict]:
    out = []
    for i in menu.items:
        row = {"id": i.id, "name": i.name, "aliases": i.aliases, "unit": i.unit, "modifiers": i.modifiers}
        if prices:
            row["price"] = i.price
        out.append(row)
    return out


# ---------------------------------------------------------------- Prompt A

MENU_SYSTEM = f"""You design realistic menus for small Indian food and grocery counters, as data for a speech-ordering system.

Return ONE JSON object:
{{"menu_id": str, "shop_type": str, "region": "City, State", "primary_language": str,
  "items": [{{"id": "kebab-case-id", "name": "Display name", "aliases": [...], "price": number,
             "unit": one of {list(UNITS)}, "modifiers": ["lowercase roman phrase", ...],
             "modifier_prices": {{"<modifier>": extra price per unit}}}}],
  "confusable_pairs": [["item-id", "item-id"], ...]}}

Requirements:
- 8 to 12 items a real shop of that type in that region sells, priced in rupees at street prices.
- aliases: 4 to 8 per item: how customers say it. Lowercase Roman spellings as people type or ASR writes them (chai, chay, chaay), short forms, and 2 or more in the primary language's native script (Devanagari for hindi/marathi, Bengali script for bengali/assamese, Gurmukhi for punjabi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam scripts, Urdu in Arabic script). For an english menu, only Roman aliases.
- No alias may belong to two items.
- unit: cup for drinks, plate for plated dishes, piece for counted things, packet for packs, kg or gram for loose goods sold by weight.
- modifiers: 0 to 5 lowercase Roman phrases customers really ask for (kam spicy, extra butter, bina cheeni, parcel, less sugar). modifier_prices only for modifiers that cost extra; keys must be in modifiers.
- At least 2 confusable pairs: items a customer or ASR could mix up because their names overlap (chai / masala chai, idli / idli vada, plain dosa / masala dosa, cheeni / cheeni kam is a modifier not an item). List them in confusable_pairs; their Roman names or aliases must share a word or be spelt alike.
- Use the exact menu_id, shop_type, region and primary_language you are given.
"""


def menu_user(menu_id: str, language: str, region: str, shop_type: str, avoid: list[str]) -> str:
    return json.dumps({"menu_id": menu_id, "primary_language": language, "region": region,
                       "shop_type": shop_type, "already_have_item_names_in_this_language": avoid[:60]},
                      ensure_ascii=False)


# ---------------------------------------------------------------- Prompt B

CONV_SYSTEM = f"""You write realistic training data for an order-taking model at busy Indian food counters.

Each conversation is one customer placing an order over several turns, while the counter operator (receptionist) sometimes speaks. Speech is split by a speaker-separation system: the customer's turn goes in customer_said; the operator's last few lines go in operator_recent. For every customer turn you also write order_after, the correct order after that turn, exactly as a perfect reducer would.

TRANSCRIPT STYLE (Sarvam Saaras v4 codemix output):
- Indic words in their native script; English words and English loanwords in lowercase Roman (coffee, cheese, extra, cancel, plate, parcel, sugar free).
- Menu item names may come out either way: native script or lowercase Roman, as in the style examples.
- Quantities mostly as digits ("2 masala dosa", "250 gram"); sometimes native number words or fractions (आधा, ஒன்றரை, दो, এক).
- Regional address words: {json.dumps(ADDRESS_WORDS, ensure_ascii=False)}.
- Real speech: self-corrections, fillers, half sentences, people talking to friends.
- Write each conversation in its language's own script (given as "script" in the request: Gurmukhi for punjabi, Odia for odia, Urdu in Perso-Arabic...), never another language's script. Conversations whose language is english have no Indic script at all.
- order_after.language follows the script of THAT turn's customer_said: a turn with no Indic script at all ("yes", "2 masala dosa") is "english", even inside a Tamil conversation.
ASR noise levels:
{_NOISE_TEXT}

OPERATOR CONTEXT (operator_recent):
- 0 to 3 operator lines, oldest first, each {{"text": str, "seconds_ago": number}}; seconds_ago counts back from this customer turn, so a line keeps ageing in later turns, and only the last 3 are kept.
- Operator lines are mostly short: a clarifying question ("dosa crispy venuma?"), an add-on offer ("vada kuda?"), "kuch aur?", "cheese khatam hai", a price. The operator talks to everyone at the counter, so some lines are meant for other customers.
- The customer often answers with a short reply ("ஆமா", "yes but less", "nahi").
- Speaker separation is imperfect: in crosstalk_bleed turns a few words of the operator's line (or a passer-by) leak into the start or end of customer_said.

SCENARIOS (every turn is labelled with the one it exercises most):
{_SCENARIOS_TEXT}

LABELLING RULES (order_after must follow all of them):
{_RULES_TEXT}

Every order_after line has this shape (all fields, every time):
{_LINE_SCHEMA}
In order_after, write an explicit id on EVERY line: existing lines keep theirs, new lines take the next unused number. Example: lines l1, l2; l2 is cancelled; the next new line is l3, never l2.

OUTPUT: one JSON object
{{"conversations": [{{"conv_id": str, "turns": [{{"scenario": str, "operator_recent": [...], "customer_said": str,
  "order_after": {{"lines": [...], "language": str}}}}]}}]}}
Write exactly the conversations requested, with their conv_id, language, noise level and number of turns, covering the scenarios listed for each (others may appear too). Make every utterance different; vary items, phrasing and length.
"""


def conv_user(menu: ShopMenu, specs: list[dict], style: list[dict]) -> str:
    return json.dumps({"menu": {"menu_id": menu.menu_id, "shop_type": menu.shop_type, "region": menu.region,
                                "items": compact_menu(menu)},
                       "style_examples": style,
                       "conversations_to_write": specs}, ensure_ascii=False)


# ---------------------------------------------------------------- Prompt C

VERIFY_SYSTEM = f"""You are the order reducer at a busy Indian food counter. For each task, read the menu, the customer's current order, the operator's recent lines and what the customer just said, and return the customer's full order after this turn.

Transcripts come from speech recognition (Indic words in native script, English in lowercase Roman, quantities mostly as digits) and may contain errors, operator words leaking in, or background chatter.

RULES:
{_RULES_TEXT}

Line ids: keep the id of every existing line you keep. Number new lines from the task's next_new_line_id upward (if it is "l4", new lines are l4, l5, ...).

Every line has this shape:
{_LINE_SCHEMA}

OUTPUT: one JSON object {{"results": [{{"task_id": str, "order_after": {{"lines": [...], "language": str}}}}]}}, one result per task, in the same order.
"""


def verify_user(menus: dict[str, ShopMenu], tasks: list[dict]) -> str:
    used = sorted({t["menu_id"] for t in tasks})
    return json.dumps({"menus": {mid: compact_menu(menus[mid]) for mid in used}, "tasks": tasks},
                      ensure_ascii=False)
