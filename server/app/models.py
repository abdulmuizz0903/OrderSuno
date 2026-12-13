"""Data models. Field names mirror docs/contract.md exactly (snake_case).

Money and quantities are floats rounded to 2 places, so they serialise as
JSON numbers (the contract forbids strings).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

Unit = Literal["piece", "cup", "plate", "kg", "gram", "packet"]
ClipColor = Literal["marigold", "parrot", "rani", "peacock"]
OrderStatus = Literal["live", "confirmed", "paid", "discarded"]

CLIP_COLORS: list[ClipColor] = ["marigold", "parrot", "rani", "peacock"]


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MenuItem(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    price: float  # per unit
    unit: Unit = "piece"
    modifiers: list[str] = []
    # Extra charge per unit for a modifier, e.g. {"extra cheese": 10}.
    modifier_prices: dict[str, float] = {}


class Menu(BaseModel):
    items: list[MenuItem]

    def get(self, item_id: str | None) -> MenuItem | None:
        if not item_id:
            return None
        return next((i for i in self.items if i.id == item_id), None)

    def by_name(self, name: str | None) -> MenuItem | None:
        if not name:
            return None
        low = name.strip().lower()
        return next((i for i in self.items if i.name.lower() == low or i.id == low), None)

    def keyterms(self) -> list[str]:
        """Item names and Roman aliases, for the transcription provider."""
        terms: list[str] = []
        for item in self.items:
            for term in [item.name, *item.aliases]:
                if term.isascii() and term not in terms:
                    terms.append(term)
        return terms


class PerUnitModifier(BaseModel):
    count: float
    modifiers: list[str]


class OrderLine(BaseModel):
    id: str
    menu_item_id: str | None
    name: str
    unit: Unit
    heard_as: str
    quantity: float
    modifiers: list[str] = []
    per_unit_modifiers: list[PerUnitModifier] = []
    line_total: float = 0
    confidence: float = 1.0
    needs_review: bool = False
    suggestion: str | None = None
    # The customer said it in another language or word ("காபி", "tea") and it
    # was matched to this menu item. Set by the server (pricing), shown on the slip.
    translated: bool = False


class Order(BaseModel):
    id: str
    customer_id: str
    color: ClipColor
    lines: list[OrderLine] = []
    total: float = 0
    status: OrderStatus = "live"
    language: str = "english"  # see docs/contract.md for the 13 values
    heard: list[str] = []
    updated_at: str = Field(default_factory=now_iso)


class OperatorLine(BaseModel):
    text: str
    at: float  # time.monotonic() seconds, for "last 3 operator lines" context
