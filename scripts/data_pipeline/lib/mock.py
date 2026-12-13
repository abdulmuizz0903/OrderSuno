"""Offline stand-in for the LLM (LLM_MOCK=1): tests plumbing, not quality.

It returns well-formed answers for each task, with deliberate faults so the
validator, rejection log, cascade guard and quota failover all get exercised:
- about 1 conversation in 4 reuses a deleted line id on a late turn (rejected);
- the verifier disagrees on about 1 turn in 8 (cascade to review);
- MOCK_DAILY_LIMIT=N makes the primary mock provider report a spent daily quota;
- MOCK_CRASH_AFTER=N kills the process after N calls (to test resume).
"""

from __future__ import annotations

import hashlib
import json
import os
import random

from .config import env_int, paths
from .schema import LANGUAGE_SCRIPT, SCRIPT_RANGES
from .store import read_jsonl
from .taxonomy import ADDRESS_WORDS

_calls = 0


def _h(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def respond(prov, task: str, system: str, user: str) -> str:
    global _calls
    _calls += 1
    crash = env_int("MOCK_CRASH_AFTER", 0)
    if crash and _calls > crash:
        os._exit(99)  # simulate a hard crash: no cleanup, no checkpoint
    limit = env_int("MOCK_DAILY_LIMIT", 0)
    if limit and prov.model == "mock-primary" and _calls > limit:
        from .llm import _DailyQuota
        raise _DailyQuota("mock: requests per day exceeded")
    data = json.loads(user)
    if task == "menu":
        return json.dumps(_menu(data), ensure_ascii=False)
    if task == "conversations":
        return json.dumps(_conversations(data), ensure_ascii=False)
    if task == "verify":
        return json.dumps(_verify(data), ensure_ascii=False)
    raise ValueError(f"mock has no task {task!r}")


def _native(language: str, n: int) -> str:
    script = LANGUAGE_SCRIPT.get(language)
    if not script:
        return ""
    start = 0x0628 if script == "arabic" else SCRIPT_RANGES[script][0] + 0x15  # consonants
    return "".join(chr(start + (n + k) % 10) for k in range(3))


def _menu(req: dict) -> dict:
    lang = req["primary_language"]
    base = [("tea", "Tea", "cup"), ("masala-tea", "Masala tea", "cup"), ("dosa", "Dosa", "plate"),
            ("masala-dosa", "Masala dosa", "plate"), ("vada", "Vada", "piece"), ("idli-vada", "Idli vada", "plate"),
            ("samosa", "Samosa", "piece"), ("sugar", "Sugar", "kg")]
    items = []
    for n, (iid, name, unit) in enumerate(base):
        aliases = [name.lower(), f"{name.lower()} {req['menu_id']}"]
        if lang != "english":
            aliases += [_native(lang, n) + str(n), _native(lang, n + 3) + str(n)]
        items.append({"id": iid, "name": name, "aliases": aliases, "price": 10 + 5 * n, "unit": unit,
                      "modifiers": ["extra", "kam spicy"] if unit != "kg" else [], "modifier_prices": {}})
    return {"menu_id": req["menu_id"], "shop_type": req["shop_type"], "region": req["region"],
            "primary_language": lang, "items": items,
            "confusable_pairs": [["tea", "masala-tea"], ["dosa", "masala-dosa"]]}


def _line(lid: str, item: dict, qty: float) -> dict:
    return {"id": lid, "menu_item_id": item["id"], "heard_as": item["aliases"][0], "quantity": qty,
            "modifiers": [], "per_unit_modifiers": [], "confidence": 0.95, "suggestion": None}


def _conversations(req: dict) -> dict:
    menu = req["menu"]
    items = [i for i in menu["items"] if i["unit"] not in ("kg", "gram")] or menu["items"]
    out = []
    for spec in req["conversations_to_write"]:
        rng = random.Random(_h(spec["conv_id"]))
        lang = spec["language"]
        addr = ADDRESS_WORDS.get(lang, "boss").split(" / ")[0]
        a, b, c = rng.sample(items, 3)
        qa = rng.randint(1, 4)
        salt = f"{spec['conv_id'][-4:]}"
        lines = [_line("l1", a, qa)]
        turns = [{"scenario": "single_item", "operator_recent": [],
                  "customer_said": f"{addr} {qa} {a['aliases'][0]} {salt}", "order_after": {"lines": lines}}]
        lines = [_line("l1", a, qa + 1)]
        turns.append({"scenario": "additive_more", "operator_recent": [{"text": "aur kuch?", "seconds_ago": 4.0}],
                      "customer_said": f"{addr} one more {a['aliases'][0]} {salt}", "order_after": {"lines": lines}})
        lines = lines + [_line("l2", b, 2)]
        turns.append({"scenario": "multi_item", "operator_recent": [{"text": "aur kuch?", "seconds_ago": 9.0}],
                      "customer_said": f"2 {b['aliases'][0]} bhi {salt}", "order_after": {"lines": lines}})
        lines = [l for l in lines if l["id"] != "l2"]
        turns.append({"scenario": "named_removal", "operator_recent": [],
                      "customer_said": f"{b['aliases'][0]} cancel {salt}", "order_after": {"lines": lines}})
        bad = _h(spec["conv_id"]) % 4 == 0
        lines = lines + [_line("l2" if bad else "l3", c, 1)]  # l2 here is a reused id
        turns.append({"scenario": "verb_number", "operator_recent": [],
                      "customer_said": f"{c['aliases'][0]} do {salt}", "order_after": {"lines": lines}})
        turns = turns[:max(1, int(spec.get("turns", 5)))]
        for t in turns:
            if lang == "english":
                t["customer_said"] = "".join(ch for ch in t["customer_said"] if ch.isascii()).strip() or "ok"
            else:
                t["customer_said"] = _native(lang, 1) + " " + t["customer_said"]
            t["order_after"]["language"] = lang
        out.append({"conv_id": spec["conv_id"], "turns": turns})
    return {"conversations": out}


def _verify(req: dict) -> dict:
    """Look up what Prompt B wrote (the mock can cheat) and disagree now and then."""
    truth = {}
    for conv in read_jsonl(paths.out / "conversations" / "conversations.jsonl"):
        for t in conv["turns"]:
            truth[f"{conv['conv_id']}#{t['turn_index']}"] = t["order_after"]
    results = []
    for task in req["tasks"]:
        order = json.loads(json.dumps(truth.get(task["task_id"], {"lines": [], "language": "english"})))
        if _h(task["task_id"]) % 8 == 0 and order["lines"]:
            order["lines"][0]["quantity"] += 1
        results.append({"task_id": task["task_id"], "order_after": order})
    return {"results": results}
