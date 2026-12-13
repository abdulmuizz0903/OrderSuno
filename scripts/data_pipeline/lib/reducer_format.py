"""The reducer's prompt and message format, byte for byte as the server builds it.

`menu_json` and `user_message` copy server/app/reducer/llm.py (`_menu_json`
and the json.dumps in `reduce_llm`). The system prompt is the server's
SYSTEM_PROMPT extended for the agreed changes: 12 Indic languages plus
english, off-menu confidence <= 0.6, matched >= 0.75. When the server adopts
this prompt, training and serving see identical input.
"""

from __future__ import annotations

import json

from .schema import ReducerOrder, ShopMenu, current_order_view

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


def menu_json(menu: ShopMenu) -> str:
    """Prices are left out on purpose: the model never does arithmetic."""
    items = [{"id": i.id, "name": i.name, "aliases": i.aliases, "unit": i.unit, "modifiers": i.modifiers}
             for i in menu.items]
    return json.dumps(items, ensure_ascii=False)


def system_message(menu: ShopMenu) -> str:
    return REDUCER_SYSTEM_PROMPT + menu_json(menu)


def user_message(current_lines, operator_recent: list[dict], customer_said: str) -> str:
    current = current_order_view(current_lines)
    ops = [{"text": o["text"], "seconds_ago": round(float(o["seconds_ago"]), 1)} for o in operator_recent[-3:]]
    return json.dumps({"current_order": current, "operator_recent": ops, "customer_said": customer_said},
                      ensure_ascii=False)


def target_message(order: ReducerOrder) -> str:
    return json.dumps(order.model_dump(), ensure_ascii=False)
