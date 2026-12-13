"""Schemas, mirroring the server exactly.

MenuItem mirrors server/app/models.py. ReducerLine / ReducerOrder mirror
LlmLine / LlmOrder in server/app/reducer/llm.py: the reducer's real output.
The one agreed difference: `language` takes the 12 Indic languages plus
english (the server still allows only hinglish | hindi | bengali | english).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

UNITS = ("piece", "cup", "plate", "kg", "gram", "packet")
Unit = Literal["piece", "cup", "plate", "kg", "gram", "packet"]

INDIC_LANGUAGES = ("hindi", "bengali", "marathi", "tamil", "telugu", "kannada", "malayalam",
                   "gujarati", "punjabi", "odia", "assamese", "urdu")
LANGUAGES = (*INDIC_LANGUAGES, "english")

# Unicode blocks. Hindi and Marathi share Devanagari; Bengali and Assamese share
# the Bengali block; Urdu uses Arabic script.
SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F), "bengali": (0x0980, 0x09FF), "gurmukhi": (0x0A00, 0x0A7F),
    "gujarati": (0x0A80, 0x0AFF), "odia": (0x0B00, 0x0B7F), "tamil": (0x0B80, 0x0BFF),
    "telugu": (0x0C00, 0x0C7F), "kannada": (0x0C80, 0x0CFF), "malayalam": (0x0D00, 0x0D7F),
    "arabic": (0x0600, 0x06FF),
}
LANGUAGE_SCRIPT = {
    "hindi": "devanagari", "marathi": "devanagari", "bengali": "bengali", "assamese": "bengali",
    "punjabi": "gurmukhi", "gujarati": "gujarati", "odia": "odia", "tamil": "tamil", "telugu": "telugu",
    "kannada": "kannada", "malayalam": "malayalam", "urdu": "arabic",
}
_INDIC_RE = re.compile("[" + "".join(f"\\u{a:04x}-\\u{b:04x}" for a, b in SCRIPT_RANGES.values()) + "]")


def script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in text:
        code = ord(ch)
        for name, (a, b) in SCRIPT_RANGES.items():
            if a <= code <= b:
                counts[name] = counts.get(name, 0) + 1
                break
    return counts


def has_indic(text: str) -> bool:
    return bool(_INDIC_RE.search(text))


# ---------------------------------------------------------------- menus

class MenuItem(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    price: float
    unit: Unit = "piece"
    modifiers: list[str] = []
    modifier_prices: dict[str, float] = {}


class ShopMenu(BaseModel):
    menu_id: str
    shop_type: str
    region: str
    primary_language: str
    items: list[MenuItem]

    def get(self, item_id: str | None) -> MenuItem | None:
        return next((i for i in self.items if i.id == item_id), None) if item_id else None

    def by_name(self, name: str | None) -> MenuItem | None:
        if not name:
            return None
        low = name.strip().lower()
        return next((i for i in self.items if i.name.lower() == low or i.id == low), None)


# ---------------------------------------------------------------- reducer I/O

class PerUnitModifier(BaseModel):
    count: float
    modifiers: list[str]


class ReducerLine(BaseModel):
    id: str | None
    menu_item_id: str | None
    heard_as: str
    quantity: float
    modifiers: list[str] = Field(default_factory=list)
    per_unit_modifiers: list[PerUnitModifier] = Field(default_factory=list)
    confidence: float
    suggestion: str | None = None


class ReducerOrder(BaseModel):
    lines: list[ReducerLine]
    language: str


class OperatorUtterance(BaseModel):
    text: str
    seconds_ago: float


def current_order_view(lines: list[ReducerLine]) -> list[dict]:
    """What the reducer receives as current_order: exactly the fields reduce_llm sends."""
    return [{"id": l.id, "menu_item_id": l.menu_item_id, "heard_as": l.heard_as, "quantity": l.quantity,
             "modifiers": l.modifiers, "per_unit_modifiers": [p.model_dump() for p in l.per_unit_modifiers]}
            for l in lines]
