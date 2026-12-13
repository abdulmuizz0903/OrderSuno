"""Counter setup that must survive a restart: the shop's UPI details and the
operator's voice. Both live in the database (see db.py)."""

from __future__ import annotations

import logging
from contextvars import ContextVar
import re

import numpy as np
from pydantic import BaseModel, field_validator

from .config import settings
from .db import db, local_now
from .scoped import Scoped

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
    """The shop's UPI details (settings table) and the operator's voice print (operator table)."""

    def __init__(self) -> None:
        self._shop: Shop | None = None

    @property
    def shop(self) -> Shop:
        if self._shop is None:
            self._shop = self._load_shop()
        return self._shop

    def _load_shop(self) -> Shop:
        try:
            saved = db.get_setting("shop")
            if saved:
                return Shop.model_validate(saved)
        except Exception:
            log.exception("Could not read the shop details; using the defaults")
        try:
            return Shop(upi_vpa=settings.upi_vpa, shop_name=settings.shop_name)
        except ValueError:
            log.warning("UPI_VPA in the environment is not a valid UPI ID; ignoring it")
            return Shop(shop_name=settings.shop_name or "OrderSuno")

    def save_shop(self, shop: Shop) -> Shop:
        db.set_setting("shop", shop.model_dump())
        self._shop = shop
        return shop

    def load_voice(self) -> np.ndarray | None:
        try:
            row = db.one("SELECT embedding FROM operator WHERE id = 1")
            if row:
                return np.frombuffer(row["embedding"], dtype=np.float32).copy()
        except Exception:
            log.exception("Could not read the saved operator voice")
        return None

    def save_voice(self, embedding: np.ndarray | None) -> None:
        with db.tx() as conn:
            if embedding is None:
                conn.execute("DELETE FROM operator")
            else:
                conn.execute("INSERT OR REPLACE INTO operator (id, embedding, updated_at) VALUES (1, ?, ?)",
                             (np.asarray(embedding, dtype=np.float32).tobytes(), local_now()))

    def reload(self) -> None:
        self._shop = None


active_setup: ContextVar[SetupStore | None] = ContextVar("active_setup", default=None)
setup_store: SetupStore = Scoped(active_setup, SetupStore())  # type: ignore[assignment]
