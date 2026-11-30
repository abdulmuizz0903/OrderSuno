"""Every rupee is computed here, from the menu. The reducers never do arithmetic."""

from __future__ import annotations

from ..config import settings
from ..models import Menu, Order, OrderLine


def _money(value: float) -> float:
    return round(value + 1e-9, 2)


def price_line(line: OrderLine, menu: Menu) -> OrderLine:
    item = menu.get(line.menu_item_id)
    # A flagged line with a suggestion is priced as the suggestion, so the
    # total is right in the common case; the "?" chip asks the operator to confirm.
    priced_as = item or menu.by_name(line.suggestion)

    if item:
        line.name = item.name
        line.unit = item.unit
    elif priced_as:
        line.unit = priced_as.unit
        line.name = line.name or line.heard_as
    else:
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
    return line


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
