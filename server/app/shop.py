"""Counter setup that must survive a restart: the shop's UPI details and the
operator's voice. Both live in DATA_DIR next to the menu and the hisaab."""

from __future__ import annotations

import json
import logging
import re

import numpy as np
from pydantic import BaseModel, field_validator

from .config import settings

log = logging.getLogger(__name__)

# name@handle: letters, digits, dot, dash, underscore; the handle starts with a letter.
_VPA = re.compile(r"^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,64}$")


class Shop(BaseModel):
    # Empty means "no UPI ID yet": the bill shows a demo QR that can't move money.
    upi_vpa: str = ""
    shop_name: str = "OrderSuno"

    @field_validator("upi_vpa")
    @classmethod
    def _check_vpa(cls, value: str) -> str:
        value = value.strip()
        if value and not _VPA.match(value):
            raise ValueError("UPI ID should look like yourshop@okaxis")
        return value

    @field_validator("shop_name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Shop name can't be empty")
        return value[:60]


class SetupStore:
    def __init__(self, in_memory: bool = False) -> None:
        self.in_memory = in_memory  # a visitor's counter on the public demo
        self.shop_path = settings.data_dir / "shop.json"
        self.voice_path = settings.data_dir / "operator_voice.npy"
        self.shop = Shop() if in_memory else self._load_shop()

    def _load_shop(self) -> Shop:
        try:
            if self.shop_path.exists():
                return Shop.model_validate_json(self.shop_path.read_text(encoding="utf-8"))
        except Exception:
            log.exception("Could not read %s; using the defaults", self.shop_path)
        try:
            return Shop(upi_vpa=settings.upi_vpa, shop_name=settings.shop_name)
        except ValueError:
            log.warning("UPI_VPA in the environment is not a valid UPI ID; ignoring it")
            return Shop(shop_name=settings.shop_name or "OrderSuno")

    def save_shop(self, shop: Shop) -> Shop:
        self.shop = shop
        if self.in_memory:
            return shop
        self.shop_path.parent.mkdir(parents=True, exist_ok=True)
        self.shop_path.write_text(json.dumps(shop.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        return shop

    def load_voice(self) -> np.ndarray | None:
        if self.in_memory:
            return None
        try:
            if self.voice_path.exists():
                return np.load(self.voice_path)
        except Exception:
            log.exception("Could not read the saved operator voice")
        return None

    def save_voice(self, embedding: np.ndarray | None) -> None:
        if self.in_memory:
            return
        if embedding is None:
            self.voice_path.unlink(missing_ok=True)
            return
        self.voice_path.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.voice_path, embedding)


setup_store = SetupStore()
