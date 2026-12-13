"""One private counter per browser, for the online preview (MULTI_COUNTER).

Every visitor gets a whole shop of their own, in memory: database (orders,
menu, settings), menu, UPI details, operator voice and live counter. The
browser sends its id with every request (X-Counter-Id, or ?counter= on the
socket); `use()` makes that visitor's objects the active ones for the
request, through the Scoped stand-ins in db, menu, shop and counter.

Nothing is written to disk. The least recently used visitor is dropped once
there are more than MAX_COUNTERS, and everything resets when the server
restarts (on Render's free plan, after 15 idle minutes).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from contextlib import contextmanager
from typing import Iterator

from .config import settings
from .counter import Counter, active_counter
from .db import Database, active_db
from .menu import MenuStore, active_menu
from .shop import SetupStore, active_setup

log = logging.getLogger(__name__)

_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class Visitor:
    def __init__(self, visitor_id: str) -> None:
        self.id = visitor_id
        self.db = Database(in_memory=True)
        self.menu = MenuStore()
        self.setup = SetupStore()
        self.counter = Counter()
        self.last_used = time.monotonic()


_visitors: OrderedDict[str, Visitor] = OrderedDict()


def get(visitor_id: str | None) -> Visitor:
    """This browser's counter, made on first use. A missing or odd id gets a
    throwaway one that is never stored: it can't land on someone else's
    counter, and health checks or bots can't crowd real visitors out."""
    if not visitor_id or not _ID.match(visitor_id):
        return Visitor("anon")
    visitor = _visitors.get(visitor_id)
    if visitor is None:
        visitor = Visitor(visitor_id)
        _visitors[visitor_id] = visitor
        while len(_visitors) > settings.max_counters:
            _, old = _visitors.popitem(last=False)
            old.db.close()
            log.info("Dropped the least recently used preview counter")
    _visitors.move_to_end(visitor_id)
    visitor.last_used = time.monotonic()
    return visitor


@contextmanager
def use(visitor: Visitor) -> Iterator[Visitor]:
    """Make this visitor's database, menu, shop and counter the active ones."""
    tokens = [
        (active_db, active_db.set(visitor.db)),
        (active_menu, active_menu.set(visitor.menu)),
        (active_setup, active_setup.set(visitor.setup)),
        (active_counter, active_counter.set(visitor.counter)),
    ]
    try:
        yield visitor
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


async def watch_stale() -> None:
    """Every visitor's slips: ask "Customer chala gaya?" when one goes untouched."""
    while True:
        await asyncio.sleep(5)
        for visitor in list(_visitors.values()):
            with use(visitor):
                try:
                    await visitor.counter.check_stale()
                except Exception:
                    log.exception("Stale check failed for a preview counter")


def count() -> int:
    return len(_visitors)
