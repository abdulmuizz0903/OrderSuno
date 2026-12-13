"""Line ids: l1, l2, ... per order, never reused.

The counter keeps, per order, the next number to hand out (one past the
highest ever issued). Removing l2 and then adding a line gives l3, not l2
again, so an operator edit or a late event aimed at the old l2 can never land
on a different item.
"""

from __future__ import annotations

from ..models import OrderLine


def line_number(line_id: str) -> int | None:
    return int(line_id[1:]) if line_id[1:].isdigit() else None


def highest_line_number(lines: list[OrderLine]) -> int:
    return max((n for l in lines if (n := line_number(l.id)) is not None), default=0)


def first_free_line_id(lines: list[OrderLine], next_line_id: int | None = None) -> int:
    """The number for the next new line: the order's counter, but never below
    one past an id already on the slip."""
    return max(highest_line_number(lines) + 1, next_line_id or 1)
