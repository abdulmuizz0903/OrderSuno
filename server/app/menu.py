"""The shop menu: a sensible chai-stall default, saved in the database when edited."""

from __future__ import annotations

import logging
from contextvars import ContextVar

from .db import db
from .models import Menu, MenuItem
from .scoped import Scoped

log = logging.getLogger(__name__)

DEFAULT_MENU = Menu(items=[
    MenuItem(id="chai", name="Chai", unit="cup", price=20,
             aliases=["chai", "chay", "chaay", "tea", "cutting", "cutting chai", "चाय", "চা"],
             modifiers=["kadak", "cutting", "cheeni kam", "bina cheeni", "extra cheeni", "adrak", "elaichi", "masala"]),
    MenuItem(id="coffee", name="Coffee", unit="cup", price=30,
             aliases=["coffee", "kofi", "koffee", "cold coffee", "कॉफी", "कोफी", "কফি"],
             modifiers=["cheeni kam", "bina cheeni", "extra cheeni", "strong"]),
    MenuItem(id="bun-maska", name="Bun maska", unit="piece", price=30,
             aliases=["bun maska", "bun maaska", "bun butter", "maska bun", "बन मस्का"],
             modifiers=["extra maska"]),
    MenuItem(id="samosa", name="Samosa", unit="piece", price=15,
             aliases=["samosa", "samose", "samosey", "samosas", "shingara", "singara", "समोसा", "समोसे", "সিঙ্গারা"],
             modifiers=["chutney", "garam"]),
    MenuItem(id="maggi", name="Maggi", unit="plate", price=50,
             aliases=["maggi", "maggie", "magi", "noodles", "मैगी"],
             modifiers=["extra cheese", "cheese", "spicy", "kam spicy", "double masala", "egg"],
             modifier_prices={"extra cheese": 10, "cheese": 10, "double masala": 5, "egg": 15}),
    MenuItem(id="paratha", name="Paratha", unit="piece", price=40,
             aliases=["paratha", "parantha", "parathe", "paranthe", "aloo paratha", "पराठा", "पराठे", "পরোটা"],
             modifiers=["extra butter", "achaar", "dahi"],
             modifier_prices={"extra butter": 10, "dahi": 15}),
    MenuItem(id="fried-rice", name="Fried rice", unit="plate", price=80,
             aliases=["fried rice", "fry rice", "फ्राइड राइस"],
             modifiers=["spicy", "kam spicy", "egg"],
             modifier_prices={"egg": 20}),
    MenuItem(id="coke", name="Coke", unit="piece", price=40,
             aliases=["coke", "coca cola", "cola", "thanda", "cold drink", "कोक"],
             modifiers=["chilled"]),
    MenuItem(id="parle-g", name="Parle-G", unit="packet", price=10,
             aliases=["parle g", "parle-g", "parleg", "parle", "biscuit", "biskut"]),
    MenuItem(id="sugar", name="Sugar", unit="kg", price=50,
             aliases=["sugar", "cheeni", "chini", "shakkar", "चीनी", "চিনি"]),
    MenuItem(id="vada-pav", name="Vada pav", unit="piece", price=20,
             aliases=["vada pav", "wada pav", "vadapav", "bada pav"],
             modifiers=["extra chutney", "tikha"]),
])


class MenuStore:
    """The menu lives in the database (menu_items); until it is edited, the default."""

    def __init__(self) -> None:
        self._menu: Menu | None = None

    @property
    def menu(self) -> Menu:
        if self._menu is None:
            self._menu = self._load()
        return self._menu

    def _load(self) -> Menu:
        try:
            rows = db.query("SELECT body FROM menu_items ORDER BY position")
            if rows:
                return Menu(items=[MenuItem.model_validate_json(r["body"]) for r in rows])
        except Exception:  # a broken row should never stop the counter
            log.exception("Could not read the menu from the database, using the default menu")
        return DEFAULT_MENU.model_copy(deep=True)

    def replace(self, menu: Menu) -> Menu:
        ids = [i.id for i in menu.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Menu item ids must be unique")
        with db.tx() as conn:
            conn.execute("DELETE FROM menu_items")
            conn.executemany(
                "INSERT INTO menu_items (id, position, name, price, unit, body) VALUES (?, ?, ?, ?, ?, ?)",
                [(i.id, pos, i.name, i.price, i.unit, i.model_dump_json()) for pos, i in enumerate(menu.items)])
        self._menu = menu
        return menu

    def reload(self) -> None:
        self._menu = None


active_menu: ContextVar[MenuStore | None] = ContextVar("active_menu", default=None)
menu_store: MenuStore = Scoped(active_menu, MenuStore())  # type: ignore[assignment]
