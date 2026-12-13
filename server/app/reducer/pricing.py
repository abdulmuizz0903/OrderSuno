"""Every rupee is computed here, from the menu. The reducers never do arithmetic."""

from __future__ import annotations

from difflib import SequenceMatcher

from ..config import settings
from ..models import Menu, Order, OrderLine
from .text import normalize, sound_key


def _money(value: float) -> float:
    return round(value + 1e-9, 2)


def price_line(line: OrderLine, menu: Menu) -> OrderLine:
    item = menu.get(line.menu_item_id)
    # A line not matched to the menu costs nothing until the operator settles it
    # (accept the suggestion, pick an item, or remove it). Charging the guess put
    # "pasta ₹40" on bills, priced as the Paratha it only sounded like.
    suggested = menu.by_name(line.suggestion)
    priced_as = item

    if item:
        line.name = item.name
        line.unit = item.unit
    else:
        if suggested:
            line.unit = suggested.unit
        line.name = line.name or line.heard_as

    total = 0.0
    if priced_as:
        total = priced_as.price * line.quantity
        extras = priced_as.modifier_prices
        total += sum(extras.get(m, 0) for m in line.modifiers) * line.quantity
        for part in line.per_unit_modifiers:
            total += sum(extras.get(m, 0) for m in part.modifiers) * part.count
    line.line_total = _money(total)

    line.needs_review = item is None or line.confidence < settings.review_confidence
    if not line.needs_review:
        line.suggestion = None
    line.translated = bool(item) and is_translation(line.heard_as, item.name)
    return line


def is_translation(heard: str, menu_name: str) -> bool:
    """Was the menu item said in other words? "காபி" or "tea" for Chai: yes.
    "chay", "samose", "cutting chai" for Chai / Samosa: no, that's the same word.

    Any letter outside the menu name's script counts as another language. Same
    script: a translation unless some word sounds like a word of the menu name.
    """
    heard = (heard or "").strip()
    if not heard:
        return False
    menu_latin = all(ord(c) < 0x250 for c in menu_name if c.isalpha())
    if menu_latin and any(c.isalpha() and ord(c) >= 0x250 for c in heard):
        return True
    said = [w for w in (sound_key(w) for w in normalize(heard).split()) if w != ","]
    menu = [sound_key(w) for w in normalize(menu_name).split() if w != ","]
    pairs = [(a, b) for a in said for b in menu] + [("".join(said), "".join(menu))]  # "vadapav"
    return not any(SequenceMatcher(None, a, b).ratio() >= 0.75 for a, b in pairs)


def price_order(order: Order, menu: Menu) -> Order:
    order.lines = [price_line(line, menu) for line in order.lines]
    order.total = _money(sum(line.line_total for line in order.lines))
    return order


def read_back_text(order: Order) -> str:
    """What the speaker says on Confirm: "Teen Chai, ek Bun maska. Total 90 rupaye." """
    words = {0.25: "pav", 0.5: "aadha", 1: "ek", 1.5: "dedh", 2: "do", 2.5: "dhai", 3: "teen",
             4: "chaar", 5: "paanch", 6: "chhe", 7: "saat", 8: "aath", 9: "nau", 10: "das"}
    parts = []
    for line in order.lines:
        qty = line.quantity
        qty_word = words.get(qty) or (str(int(qty)) if float(qty).is_integer() else str(qty))
        unit = {"kg": " kilo", "gram": " gram"}.get(line.unit, "")
        text = f"{qty_word}{unit} {line.name}"
        if line.modifiers:
            text += f" {' '.join(line.modifiers)}"
        parts.append(text)
    total = int(order.total) if float(order.total).is_integer() else order.total
    body = ", ".join(parts) if parts else "koi item nahi"
    body = body[0].upper() + body[1:]
    return f"{body}. Total {total} rupaye."
