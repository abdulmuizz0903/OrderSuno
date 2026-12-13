#!/usr/bin/env python3
"""Talk to the local reducer exactly as the counter does, and time it.

    server/.venv/bin/python scripts/local_llm/smoke_test.py                 # model from .env / defaults
    server/.venv/bin/python scripts/local_llm/smoke_test.py --model ordersuno-e2b

Runs a short scripted conversation on the default chai-stall menu through
server/app/reducer/llm.py with REDUCER_BACKEND=local, prints each order and
the latency, and exits non-zero if any turn fails.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "server"
sys.path.insert(0, str(SERVER))

TURNS = [
    ("", "भैया 2 chai और 1 bun maska"),
    ("", "nahi nahi, teen chai kar do, ek mein cheeni kam"),
    ("Maggi spicy chalega?", "haan, par kam spicy, ek maggi"),
    ("", "bun maska cancel"),
    ("", "ek samoosa bhi"),
]


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="")
    ap.add_argument("--model", default="")
    args = ap.parse_args()
    os.environ["REDUCER_BACKEND"] = "local"
    if args.base_url:
        os.environ["LOCAL_LLM_BASE_URL"] = args.base_url
    if args.model:
        os.environ["LOCAL_LLM_MODEL"] = args.model

    from app.config import settings
    from app.menu import DEFAULT_MENU
    from app.models import OperatorLine
    from app.reducer.llm import reduce_llm

    print(f"{settings.local_llm_model} at {settings.local_llm_base_url}")
    lines, ops, next_id, times = [], [], 1, []
    for op_text, said in TURNS:
        now = time.monotonic()
        if op_text:
            ops.append(OperatorLine(text=op_text, at=now - 3))
        started = time.perf_counter()
        try:
            lines, language = await reduce_llm(lines, said, ops, DEFAULT_MENU, now, next_id)
        except Exception as exc:  # noqa: BLE001
            print(f"FAILED on {said!r}: {exc}")
            return 1
        ms = (time.perf_counter() - started) * 1000
        times.append(ms)
        next_id = max([int(l.id[1:]) for l in lines] + [next_id - 1]) + 1
        slip = "; ".join(f"{l.id} {l.quantity:g} {l.name}" + (f" {l.modifiers}" if l.modifiers else "")
                         + (f" +{[(p.count, p.modifiers) for p in l.per_unit_modifiers]}" if l.per_unit_modifiers else "")
                         + ("?" if l.menu_item_id is None else "") for l in lines)
        print(f"{ms:6.0f} ms  {said}\n          -> {slip or '(empty)'}  [{language}]")
    times.sort()
    print(f"latency p50 {times[len(times) // 2]:.0f} ms, max {times[-1]:.0f} ms "
          f"(counter budget LOCAL_LLM_TIMEOUT_S={settings.local_llm_timeout_s:g} s)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
