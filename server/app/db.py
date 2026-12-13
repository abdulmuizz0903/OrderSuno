"""The shop's database: one SQLite file, `DATA_DIR/ordersuno.db`.

What it holds:
  settings      small key/value pairs: Smart on/off, the shop's UPI details
  menu_items    the menu, one row per item, in display order
  operator      the operator's voice print (an embedding, not a recording)
  orders        every order the counter has made, in every state, with its lines
  order_events  the ledger: each status change (confirmed, paid, discarded) and who did it
  users         staff accounts (owner or staff), passwords hashed with scrypt
  sessions      who is logged in on which device

Live counter state (slips being spoken, customer voices) stays in memory; an
order is written here every time it changes, so the records are complete even
if the server stops mid-service.

On first start the older files (menu.json, shop.json, settings.json,
operator_voice.npy, hisaab.db) are copied in once and then left untouched.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Iterator

from .config import settings
from .models import Order
from .scoped import Scoped

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_items (
    id       TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    name     TEXT NOT NULL,
    price    REAL NOT NULL,
    unit     TEXT NOT NULL,
    body     TEXT NOT NULL              -- the full MenuItem as JSON (aliases, modifiers...)
);
CREATE TABLE IF NOT EXISTS operator (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    embedding  BLOB NOT NULL,           -- float32 voice print
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    uid          TEXT PRIMARY KEY,      -- unique forever; `order_id` restarts with the counter
    order_id     TEXT NOT NULL,
    customer_id  TEXT NOT NULL,
    status       TEXT NOT NULL,
    total        REAL NOT NULL,
    language     TEXT NOT NULL,
    edited       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    confirmed_at TEXT,
    paid_at      TEXT,
    discarded_at TEXT,
    day          TEXT NOT NULL,         -- local date it was opened, or paid once paid
    body         TEXT NOT NULL          -- the full Order as JSON (lines, heard...)
);
CREATE INDEX IF NOT EXISTS orders_day ON orders (day, status);
CREATE TABLE IF NOT EXISTS order_events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_uid TEXT NOT NULL REFERENCES orders (uid) ON DELETE CASCADE,
    at        TEXT NOT NULL,
    status    TEXT NOT NULL,
    total     REAL NOT NULL,
    by_user   TEXT                      -- username, or NULL for the counter itself
);
CREATE INDEX IF NOT EXISTS order_events_order ON order_events (order_uid);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('owner', 'staff')),
    created_at    TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,        -- sha256 of the cookie; the token itself is never stored
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


def local_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_order_uid() -> str:
    return uuid.uuid4().hex


class Database:
    def __init__(self, in_memory: bool = False) -> None:
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.in_memory = in_memory  # a visitor's counter on the online preview

    @property
    def path(self):
        return ":memory:" if self.in_memory else settings.data_dir / "ordersuno.db"

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if not self.in_memory:
                settings.data_dir.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.executescript(SCHEMA)
            self._conn = conn
            if not self.in_memory:
                _import_old_files(self)
        return self._conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """One transaction: everything inside commits together or not at all."""
        with self._lock:
            conn = self._connect()
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._connect().execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._connect().execute(sql, params).fetchone()

    # ------------------------------------------------------------ settings

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.tx() as conn:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                         (key, json.dumps(value, ensure_ascii=False)))

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


# The shop's database, or the visitor's own on the online preview (see scoped.py).
active_db: ContextVar[Database | None] = ContextVar("active_db", default=None)
db: Database = Scoped(active_db, Database())  # type: ignore[assignment]


class OrdersDb:
    """Every order, saved on every change, plus a ledger of status changes."""

    def save(self, uid: str, order: Order, edited: bool, by: str | None = None) -> None:
        now = local_now()
        with db.tx() as conn:
            row = conn.execute("SELECT status, day FROM orders WHERE uid = ?", (uid,)).fetchone()
            before = row["status"] if row else None
            day = now[:10] if order.status == "paid" and before != "paid" else (row["day"] if row else now[:10])
            stamp = {"confirmed": "confirmed_at", "paid": "paid_at", "discarded": "discarded_at"}.get(order.status)
            conn.execute(
                """INSERT INTO orders (uid, order_id, customer_id, status, total, language, edited,
                                       created_at, updated_at, day, body)
                   VALUES (:uid, :order_id, :customer_id, :status, :total, :language, :edited,
                           :now, :now, :day, :body)
                   ON CONFLICT (uid) DO UPDATE SET
                       status = excluded.status, total = excluded.total, language = excluded.language,
                       customer_id = excluded.customer_id, edited = excluded.edited,
                       updated_at = excluded.updated_at, day = excluded.day, body = excluded.body""",
                {"uid": uid, "order_id": order.id, "customer_id": order.customer_id, "status": order.status,
                 "total": order.total, "language": order.language, "edited": int(edited), "now": now,
                 "day": day, "body": order.model_dump_json()})
            if before != order.status:
                if stamp:
                    conn.execute(f"UPDATE orders SET {stamp} = ? WHERE uid = ?", (now, uid))
                if order.status != "live":
                    conn.execute("INSERT INTO order_events (order_uid, at, status, total, by_user) "
                                 "VALUES (?, ?, ?, ?, ?)", (uid, now, order.status, order.total, by))

    def history(self, day: str | None = None, status: str | None = None, limit: int = 200) -> list[dict]:
        """Orders for a day (newest first), each with its ledger of status changes."""
        day = day or datetime.now().date().isoformat()
        sql = "SELECT * FROM orders WHERE day = ?"
        params: list[Any] = [day]
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(limit)
        rows = db.query(sql, tuple(params))
        events: dict[str, list[dict]] = {}
        if rows:
            marks = ",".join("?" * len(rows))
            for e in db.query(f"SELECT order_uid, at, status, total, by_user FROM order_events "
                              f"WHERE order_uid IN ({marks}) ORDER BY id", tuple(r["uid"] for r in rows)):
                events.setdefault(e["order_uid"], []).append(
                    {"at": e["at"], "status": e["status"], "total": e["total"], "by": e["by_user"]})
        return [{
            "uid": r["uid"],
            "order": json.loads(r["body"]),
            "edited": bool(r["edited"]),
            "created_at": r["created_at"],
            "confirmed_at": r["confirmed_at"],
            "paid_at": r["paid_at"],
            "discarded_at": r["discarded_at"],
            "events": events.get(r["uid"], []),
        } for r in rows]

    def days(self, limit: int = 90) -> list[dict]:
        """Every day that has orders, newest first, with what was sold and what was dropped."""
        rows = db.query(
            "SELECT day, COUNT(*) AS orders, "
            "SUM(status = 'paid') AS paid, SUM(CASE WHEN status = 'paid' THEN total ELSE 0 END) AS sales, "
            "SUM(status = 'discarded') AS discarded, SUM(status IN ('live', 'confirmed')) AS open "
            "FROM orders GROUP BY day ORDER BY day DESC LIMIT ?", (limit,))
        return [{"date": r["day"], "orders": r["orders"], "paid": r["paid"], "sales": round(r["sales"] or 0, 2),
                 "discarded": r["discarded"], "open": r["open"]} for r in rows]

    def paid_on(self, day: str) -> list[sqlite3.Row]:
        return db.query("SELECT total, edited, body, paid_at FROM orders "
                        "WHERE day = ? AND status = 'paid' ORDER BY paid_at", (day,))

    def clear(self) -> None:
        with db.tx() as conn:
            conn.execute("DELETE FROM order_events")
            conn.execute("DELETE FROM orders")


orders_db = OrdersDb()


# ---------------------------------------------------------------- first start


def _import_old_files(database: Database) -> None:
    """Copy what older versions kept in loose files into the database, once."""
    conn = database._conn
    assert conn is not None
    if conn.execute("SELECT 1 FROM settings WHERE key = 'imported_files'").fetchone():
        return
    folder = settings.data_dir
    imported: list[str] = []
    try:
        conn.execute("BEGIN IMMEDIATE")
        mode = folder / "settings.json"
        if mode.exists():
            saved = json.loads(mode.read_text(encoding="utf-8"))
            if isinstance(saved.get("smart_mode"), bool):
                conn.execute("INSERT OR REPLACE INTO settings VALUES ('smart_mode', ?)",
                             (json.dumps(saved["smart_mode"]),))
                imported.append(mode.name)
        shop = folder / "shop.json"
        if shop.exists():
            conn.execute("INSERT OR REPLACE INTO settings VALUES ('shop', ?)",
                         (json.dumps(json.loads(shop.read_text(encoding="utf-8"))),))
            imported.append(shop.name)
        menu = folder / "menu.json"
        if menu.exists():
            items = json.loads(menu.read_text(encoding="utf-8"))["items"]
            for pos, item in enumerate(items):
                conn.execute("INSERT OR REPLACE INTO menu_items VALUES (?, ?, ?, ?, ?, ?)",
                             (item["id"], pos, item["name"], item["price"], item.get("unit", "piece"),
                              json.dumps(item, ensure_ascii=False)))
            imported.append(menu.name)
        voice = folder / "operator_voice.npy"
        if voice.exists():
            import numpy as np
            embedding = np.load(voice).astype(np.float32)
            conn.execute("INSERT OR REPLACE INTO operator VALUES (1, ?, ?)", (embedding.tobytes(), local_now()))
            imported.append(voice.name)
        hisaab = folder / "hisaab.db"
        if hisaab.exists():
            old = sqlite3.connect(hisaab)
            try:
                rows = old.execute("SELECT order_id, day, paid_at, total, edited, body FROM paid").fetchall()
            except sqlite3.Error:
                rows = []
            finally:
                old.close()
            for order_id, day, paid_at, total, edited, body in rows:
                order = json.loads(body)
                uid = f"imported-{order_id}"
                conn.execute(
                    """INSERT OR IGNORE INTO orders (uid, order_id, customer_id, status, total, language, edited,
                           created_at, updated_at, paid_at, day, body)
                       VALUES (?, ?, ?, 'paid', ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (uid, order.get("id", order_id), order.get("customer_id", "?"), total,
                     order.get("language", "english"), edited, paid_at, paid_at, paid_at, day, body))
                conn.execute("INSERT INTO order_events (order_uid, at, status, total) VALUES (?, ?, 'paid', ?)",
                             (uid, paid_at, total))
            imported.append(f"{hisaab.name} ({len(rows)} paid orders)")
        conn.execute("INSERT INTO settings VALUES ('imported_files', ?)", (json.dumps(imported),))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        log.exception("Could not import the old data files; starting the database empty")
        return
    if imported:
        log.info("Copied into the database: %s", ", ".join(imported))
