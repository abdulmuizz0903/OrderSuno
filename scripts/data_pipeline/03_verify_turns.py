#!/usr/bin/env python3
"""Prompt C: blind re-labelling of every generated turn, at temperature 0.

    python 03_verify_turns.py --batches 2
    python 03_verify_turns.py                 # until every turn is verified

The verifier sees what the reducer would see (menu, current_order,
operator_recent, customer_said) plus next_new_line_id, never Prompt B's
order_after. Its answer is compared with B's: same lines (kept ids by id,
new lines by content), items, quantities, modifiers, per-unit modifiers and
off-menu suggestions. Confidence, heard_as and language are not compared
(the code checks already pin them down).

Cascade guard: turns are verified in order, one turn per conversation per
batch. Once turn t disagrees, turns t+1.. are never sent (their
current_order would be built on a disputed label): t and everything after
it go to review_turns.jsonl.

Batches group conversations from the same menu, so the menu is sent once.
When a fallback from another model family is configured it is preferred, so
the verifier does not share the generator's blind spots.

Outputs in out/verify/: verdicts.jsonl (one per verified turn),
review_turns.jsonl, state.json. Progress is rebuilt from verdicts.jsonl on
every start, so re-running resumes.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter, defaultdict

from pydantic import ValidationError

from lib.config import paths
from lib.llm import LLM, QuotaExhausted
from lib.compare import compare
from lib.menus import load_menus
from lib.prompts import VERIFY_SYSTEM, verify_user
from lib.schema import ReducerLine, ReducerOrder, current_order_view
from lib.store import append_jsonl, read_jsonl, write_json_atomic

log = logging.getLogger("verify")
MAX_VERIFIER_ERRORS = 2


class Verifier:
    def __init__(self, args) -> None:
        self.args = args
        self.dir = paths.stage("verify")
        self.verdict_path = self.dir / "verdicts.jsonl"
        self.review_path = self.dir / "review_turns.jsonl"
        self.state_path = self.dir / "state.json"
        self.menus = load_menus()
        self.convs = {c["conv_id"]: c for c in read_jsonl(paths.out / "conversations" / "conversations.jsonl")}
        self.status: dict[tuple[str, int], str] = {}
        self.errors: Counter = Counter()
        self.vbatches = 0
        for v in read_jsonl(self.verdict_path):
            key = (v["conv_id"], v["turn_index"])
            if v["status"] == "error":
                self.errors[key] += 1
            else:
                self.status[key] = v["status"]
            self.vbatches = max(self.vbatches, int(v.get("vbatch", "v0")[1:] or 0))
        self.reviewed = {(r["conv_id"], r["turn_index"]) for r in read_jsonl(self.review_path)}
        self._flush_cascades()

    def next_turn(self, conv: dict) -> dict | None:
        """The first unverified turn, or None if done or halted."""
        for t in conv["turns"]:
            st = self.status.get((conv["conv_id"], t["turn_index"]))
            if st == "agree":
                continue
            if st is None:
                return t
            return None  # disagree or verifier_error: halted
        return None

    def _flush_cascades(self) -> None:
        """Every halted conversation has its later turns in review (idempotent)."""
        out = []
        for conv in self.convs.values():
            halted_at = None
            for t in conv["turns"]:
                key = (conv["conv_id"], t["turn_index"])
                st = self.status.get(key)
                if halted_at is None and st in ("disagree", "verifier_error"):
                    halted_at = t["turn_index"]
                elif halted_at is not None and key not in self.reviewed:
                    out.append({"conv_id": conv["conv_id"], "turn_index": t["turn_index"], "menu_id": conv["menu_id"],
                                "status": "skipped_after_disagreement", "halted_at": halted_at,
                                "customer_said": t["customer_said"], "b_order_after": t["order_after"]})
                    self.reviewed.add(key)
        append_jsonl(self.review_path, out)

    def plan(self) -> list[tuple[dict, dict]]:
        pending = [(c, t) for c in self.convs.values() if (t := self.next_turn(c)) is not None]
        if not pending:
            return []
        by_menu = defaultdict(list)
        for c, t in pending:
            by_menu[c["menu_id"]].append((c, t))
        # Fill the batch from the menus with most pending turns, at most --max-menus of them,
        # so each menu's JSON is sent once and free-tier calls carry a full batch.
        batch: list[tuple[dict, dict]] = []
        for menu_id in sorted(by_menu, key=lambda m: (-len(by_menu[m]), m))[:self.args.max_menus]:
            room = self.args.batch_size - len(batch)
            batch += sorted(by_menu[menu_id], key=lambda ct: ct[0]["conv_id"])[:room]
            if len(batch) >= self.args.batch_size:
                break
        return batch

    def run_batch(self, items: list[tuple[dict, dict]], llm: LLM) -> Counter:
        self.vbatches += 1
        vbatch = f"v{self.vbatches:05d}"
        tasks = []
        for conv, t in items:
            current = [ReducerLine.model_validate(l) for l in t["current_order"]]
            tasks.append({"task_id": f"{conv['conv_id']}#{t['turn_index']}", "menu_id": conv["menu_id"],
                          "current_order": current_order_view(current), "operator_recent": t["operator_recent"],
                          "customer_said": t["customer_said"], "next_new_line_id": t["next_new_line_id"]})
        gen_family = Counter(c["provider"].split(":", 1)[1] for c, _ in items).most_common(1)[0][0]
        family = next((f for f in ("gemini", "gemma", "qwen", "llama", "mistral", "deepseek", "gpt", "mock")
                       if f in gen_family.lower()), None)
        raw, provider = llm.call("verify", VERIFY_SYSTEM, verify_user(self.menus, tasks), temperature=0,
                                 max_tokens=self.args.max_output_tokens, avoid_family=family)
        results = {r.get("task_id"): r for r in (raw.get("results") or []) if isinstance(r, dict)} \
            if isinstance(raw, dict) else {}
        verdicts, reviews, stats = [], [], Counter()
        for conv, t in items:
            key = (conv["conv_id"], t["turn_index"])
            base = {"conv_id": conv["conv_id"], "turn_index": t["turn_index"], "menu_id": conv["menu_id"],
                    "vbatch": vbatch, "provider": provider}
            res = results.get(f"{conv['conv_id']}#{t['turn_index']}")
            try:
                c_order = ReducerOrder.model_validate(res["order_after"]).model_dump()
            except (TypeError, KeyError, ValidationError) as exc:
                self.errors[key] += 1
                status = "verifier_error" if self.errors[key] >= MAX_VERIFIER_ERRORS else "error"
                verdicts.append({**base, "status": status, "detail": f"bad verifier output: {str(exc)[:120]}"})
                if status == "verifier_error":
                    self.status[key] = status
                    reviews.append({**base, "status": status, "customer_said": t["customer_said"],
                                    "b_order_after": t["order_after"], "c_raw": res})
                stats[status] += 1
                continue
            prev_ids = {l["id"] for l in t["current_order"]}
            diffs = compare(t["order_after"], c_order, prev_ids)
            status = "disagree" if diffs else "agree"
            self.status[key] = status
            verdicts.append({**base, "status": status, "diff": diffs, "c_order_after": c_order})
            if diffs:
                reviews.append({**base, "status": "disagree", "scenario": t["scenario"],
                                "customer_said": t["customer_said"], "operator_recent": t["operator_recent"],
                                "current_order": t["current_order"], "b_order_after": t["order_after"],
                                "c_order_after": c_order, "diff": diffs})
                self.reviewed.add(key)
            stats[status] += 1
        append_jsonl(self.verdict_path, verdicts)
        append_jsonl(self.review_path, reviews)
        self._flush_cascades()
        self.save_state()
        return stats

    def summary(self) -> dict:
        total = sum(len(c["turns"]) for c in self.convs.values())
        counts = Counter(self.status.values())
        return {"turns": total, **counts, "skipped_after_disagreement":
                len(self.reviewed) - counts.get("disagree", 0) - counts.get("verifier_error", 0),
                "pending": sum(1 for c in self.convs.values() if self.next_turn(c) is not None)}

    def save_state(self) -> None:
        write_json_atomic(self.state_path, {"vbatches": self.vbatches, "summary": self.summary()})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batches", type=int, default=0, help="verification calls now (0 = until done)")
    ap.add_argument("--batch-size", type=int, default=10, help="turns per call (one per conversation)")
    ap.add_argument("--max-menus", type=int, default=3, help="menus mixed into one call at most")
    ap.add_argument("--max-output-tokens", type=int, default=16000)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")

    ver = Verifier(args)
    llm = LLM("verify")
    print("Providers:", llm.describe())
    if len(set(llm.families())) == 1:
        print("Note: verifier and generator share a model family; set FALLBACK_* for a more independent check.")
    ran = 0
    while not args.batches or ran < args.batches:
        items = ver.plan()
        if not items:
            break
        try:
            stats = ver.run_batch(items, llm)
        except QuotaExhausted as exc:
            ver.vbatches -= 1
            print(f"\nStopped: {exc}\nRe-run the same command to resume.")
            print("Summary:", ver.summary())
            return 75
        ran += 1
        print(f"v{ver.vbatches:05d} {sorted({c['menu_id'] for c, _ in items})} {len(items)} turns {dict(stats)}")
    print("Summary:", ver.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
