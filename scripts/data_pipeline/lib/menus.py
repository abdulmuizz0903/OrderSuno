"""Load, check and save the shop menus (data/menus.json: {"menus": [...]})."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from pydantic import ValidationError

from .config import paths
from .schema import LANGUAGE_SCRIPT, LANGUAGES, ShopMenu, has_indic, script_counts
from .store import read_json, write_json_atomic
from .validate import Invalid

MIN_ITEMS, MAX_ITEMS = 8, 14


def load_raw() -> list[dict]:
    data = read_json(paths.menus, {"menus": []})
    return data["menus"] if isinstance(data, dict) else data


def load_menus() -> dict[str, ShopMenu]:
    return {m["menu_id"]: ShopMenu.model_validate(m) for m in load_raw()}


def save_raw(menus: list[dict]) -> None:
    write_json_atomic(paths.menus, {"menus": menus})


def _roman_keys(item) -> list[str]:
    return [a.lower().strip() for a in [item.name, *item.aliases] if a.isascii() and a.strip()]


_GENERIC = {"plate", "half", "full", "special", "extra", "garam", "hot", "cold", "fresh", "with", "and", "kg",
            "gram", "packet", "cup", "piece", "small", "large", "big", "chhota", "bada", "one", "ek"}


def _confusable(a, b) -> bool:
    """Lexically close: one name inside the other as whole words ("chai" / "masala chai",
    "idli" / "idli vada"), a shared distinctive word ("egg roll" / "chicken roll"), or
    near-identical spellings ("set dose" / "set dosa")."""
    for x in _roman_keys(a):
        for y in _roman_keys(b):
            wx, wy = set(x.split()) - _GENERIC, set(y.split()) - _GENERIC
            if not wx or not wy:
                continue
            if wx < wy or wy < wx or ({w for w in wx & wy if len(w) >= 4} and x != y):
                return True
            if min(len(x), len(y)) >= 5 and SequenceMatcher(None, x, y).ratio() >= 0.8:
                return True
    return False


def confusable_pairs(menu: ShopMenu) -> list[tuple[str, str]]:
    items = menu.items
    return [(a.id, b.id) for i, a in enumerate(items) for b in items[i + 1:] if _confusable(a, b)]


def check_menu(raw: dict, taken_ids: set[str], *, min_confusable: int = 2) -> ShopMenu:
    raw = {k: v for k, v in raw.items() if k != "confusable_pairs"}
    try:
        menu = ShopMenu.model_validate(raw)
    except ValidationError as exc:
        err = exc.errors()[0]
        raise Invalid("schema", f"{err['loc']} {err['msg']}")
    if menu.menu_id in taken_ids:
        raise Invalid("menu_id_taken", menu.menu_id)
    if menu.primary_language not in LANGUAGES:
        raise Invalid("language_unknown", menu.primary_language)
    if not MIN_ITEMS <= len(menu.items) <= MAX_ITEMS:
        raise Invalid("item_count", str(len(menu.items)))
    ids = [i.id for i in menu.items]
    if len(set(ids)) != len(ids):
        raise Invalid("item_id_dup", str(ids))
    seen_alias: dict[str, str] = {}
    script = LANGUAGE_SCRIPT.get(menu.primary_language)
    for item in menu.items:
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", item.id):
            raise Invalid("item_id_format", item.id)
        if item.price <= 0:
            raise Invalid("price", f"{item.id}: {item.price}")
        if not any(a.isascii() for a in item.aliases):
            raise Invalid("no_roman_alias", item.id)
        if script and not any(script_counts(a).get(script) for a in item.aliases):
            raise Invalid("no_native_alias", f"{item.id}: needs a {script} alias")
        if menu.primary_language == "english" and not item.aliases:
            raise Invalid("no_alias", item.id)
        for alias in item.aliases:
            key = alias.strip().lower()
            if key in seen_alias and seen_alias[key] != item.id:
                raise Invalid("alias_shared", f"{alias!r} on {seen_alias[key]} and {item.id}")
            seen_alias[key] = item.id
        if any(m != m.strip().lower() or has_indic(m) for m in item.modifiers):
            raise Invalid("modifier_format", f"{item.id}: {item.modifiers}")
        extra = set(item.modifier_prices) - set(item.modifiers)
        if extra:
            raise Invalid("modifier_price_unknown", f"{item.id}: {sorted(extra)}")
    pairs = confusable_pairs(menu)
    if len(pairs) < min_confusable:
        raise Invalid("confusable_pairs", f"only {len(pairs)} confusable pair(s): {pairs}")
    return menu
