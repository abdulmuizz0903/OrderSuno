"""Per-visitor objects for the online preview (MULTI_COUNTER).

A shop's own install has one counter, one menu, one database. The public
preview gives every browser its own, so visitors never see each other's
slips. Rather than thread a "which counter" argument through every call,
the shared names (`db`, `menu_store`, `setup_store`, `counter`) are Scoped
stand-ins: they forward to the visitor's own object when one is active in
the current context (set per request in main.py), and to the shop's single
object otherwise. With MULTI_COUNTER off, nothing ever activates, so the
shop install behaves exactly as before.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Generic, TypeVar

T = TypeVar("T")


class Scoped(Generic[T]):
    def __init__(self, var: ContextVar[T | None], default: T) -> None:
        object.__setattr__(self, "_var", var)
        object.__setattr__(self, "_default", default)

    def target(self) -> T:
        return self._var.get() or self._default

    def __getattr__(self, name: str) -> Any:
        return getattr(self.target(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self.target(), name, value)
