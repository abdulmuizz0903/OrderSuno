"""The shop menu: a sensible chai-stall default, persisted when edited."""

from __future__ import annotations

import json
import logging

from .config import settings
from .models import Menu, MenuItem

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
    def __init__(self, in_memory: bool = False) -> None:
        self.path = None if in_memory else settings.data_dir / "menu.json"
        self.menu = self._load()

    def _load(self) -> Menu:
        try:
            if self.path and self.path.exists():
                return Menu.model_validate_json(self.path.read_text(encoding="utf-8"))
        except Exception:  # a broken file should never stop the counter
            log.exception("Could not read %s, using the default menu", self.path)
        return DEFAULT_MENU.model_copy(deep=True)

    def replace(self, menu: Menu) -> Menu:
        ids = [i.id for i in menu.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Menu item ids must be unique")
        self.menu = menu
        if self.path is None:
            return menu
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(menu.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        return menu


menu_store = MenuStore()
