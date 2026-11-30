"""The day's book: every paid order goes into SQLite; GET /api/hisaab sums a day."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import defaultdict
from datetime import datetime

from .config import settings
from .models import Order


class Hisaab:
    def __init__(self, in_memory: bool = False) -> None:
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None
        self._in_memory = in_memory  # a visitor's counter on the public demo: nothing on disk

    def _conn(self) -> sqlite3.Connection:
        if self._db is None:
            if self._in_memory:
                self._db = sqlite3.connect(":memory:", check_same_thread=False)
            else:
                settings.data_dir.mkdir(parents=True, exist_ok=True)
                self._db = sqlite3.connect(settings.data_dir / "hisaab.db", check_same_thread=False)
            self._db.execute("""CREATE TABLE IF NOT EXISTS paid (
                order_id TEXT PRIMARY KEY, day TEXT, paid_at TEXT, total REAL, edited INTEGER, body TEXT)""")
        return self._db

    def record(self, order: Order, edited: bool) -> None:
        now = datetime.now()
        with self._lock:
            db = self._conn()
            db.execute("INSERT OR REPLACE INTO paid VALUES (?, ?, ?, ?, ?, ?)",
                       (f"{order.id}@{now.isoformat()}" if self._exists(order.id) else order.id,
                        now.date().isoformat(), now.isoformat(timespec="seconds"), order.total, int(edited),
                        order.model_dump_json()))
            db.commit()

    def _exists(self, order_id: str) -> bool:
        return self._conn().execute("SELECT 1 FROM paid WHERE order_id = ?", (order_id,)).fetchone() is not None

    def day(self, day: str | None) -> dict:
        day = day or datetime.now().date().isoformat()
        with self._lock:
            rows = self._conn().execute(
                "SELECT total, edited, body, paid_at FROM paid WHERE day = ? ORDER BY paid_at", (day,)).fetchall()
        items: dict[str, dict] = defaultdict(lambda: {"quantity": 0.0, "sales": 0.0})
        hours: dict[str, float] = defaultdict(float)
        for total, _, body, paid_at in rows:
            order = Order.model_validate(json.loads(body))
            hours[paid_at[11:13]] += total
            for line in order.lines:
                entry = items[line.name]
                entry["name"] = line.name
                entry["unit"] = line.unit
                entry["quantity"] = round(entry["quantity"] + line.quantity, 3)
                entry["sales"] = round(entry["sales"] + line.line_total, 2)
        count = len(rows)
        edited = sum(r[1] for r in rows)
        top = sorted(items.values(), key=lambda e: e["sales"], reverse=True)
        return {
            "date": day,
            "total_sales": round(sum(r[0] for r in rows), 2),
            "order_count": count,
            "average_order": round(sum(r[0] for r in rows) / count, 2) if count else 0,
            "top_items": top[:5],
            "items": top,
            "edited_orders": edited,
            "edit_rate": round(edited / count, 3) if count else 0,  # share of orders the operator had to fix
            "by_hour": [{"hour": h, "sales": round(v, 2)} for h, v in sorted(hours.items())],
        }

    def clear(self) -> None:
        with self._lock:
            self._conn().execute("DELETE FROM paid")
            self._conn().commit()


hisaab = Hisaab()
