"""The day's book: GET /api/hisaab sums the paid orders of a day from the database."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime

from .db import orders_db
from .models import Order


class Hisaab:
    def day(self, day: str | None) -> dict:
        day = day or datetime.now().date().isoformat()
        rows = [(r["total"], r["edited"], r["body"], r["paid_at"]) for r in orders_db.paid_on(day)]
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
        orders_db.clear()


hisaab = Hisaab()
