#!/usr/bin/env python3
"""Prompt B: generate multi-turn conversations, then check every turn in code.

    python 02_generate_conversations.py --batches 2 --convs-per-batch 4    # a dry run
    python 02_generate_conversations.py                                    # until every target is met

One batch = one API call = one menu, one language, N conversations. The
language with the fewest turns so far (against --target-per-language) goes
next, and scenarios are drawn towards the ones seen least.

Outputs in out/conversations/:
  conversations.jsonl           accepted conversations (valid turns only, with state)
  rejected_conversations.jsonl  every failed check, with the reason and raw output
  batches.jsonl                 one line per finished batch
  state.json                    checkpoint: next batch number and the batch in flight

Resuming: a batch is planned and checkpointed before its call. If the run
stops, the next run replays the same plan unless its batch id already shows
up in an output file, so no batch is paid for twice.
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
from collections import Counter

from lib.config import paths
from lib.llm import LLM, QuotaExhausted
from lib.menus import confusable_pairs, load_menus
from lib.prompts import CONV_SYSTEM, conv_user
from lib.schema import LANGUAGES
from lib.store import append_jsonl, read_json, read_jsonl, write_json_atomic
from lib.taxonomy import SCENARIOS
from lib.validate import check_conversation, dedup_key

log = logging.getLogger("convs")

OPERATOR_SCENARIOS = {"operator_yes", "operator_no", "operator_yes_with_change", "crosstalk_bleed",
                      "stale_operator_context"}
NOISE_WEIGHTS = {"low": 0.4, "medium": 0.4, "high": 0.2}
LINGUA_FRANCA = {"english": 1.0, "hindi": 0.3}  # share of other-language menus these may use
SCRIPT_NAMES = {"hindi": "Devanagari", "marathi": "Devanagari", "bengali": "Bengali", "assamese": "Bengali (with ৰ, ৱ)",
                "punjabi": "Gurmukhi", "gujarati": "Gujarati", "odia": "Odia", "tamil": "Tamil", "telugu": "Telugu",
                "kannada": "Kannada", "malayalam": "Malayalam", "urdu": "Urdu (Perso-Arabic)"}


class Run:
    def __init__(self, args) -> None:
        self.args = args
        self.dir = paths.stage("conversations")
        self.conv_path = self.dir / "conversations.jsonl"
        self.rej_path = self.dir / "rejected_conversations.jsonl"
        self.batch_path = self.dir / "batches.jsonl"
        self.state_path = self.dir / "state.json"
        self.menus = load_menus()
        if not self.menus:
            raise SystemExit(f"No menus in {paths.menus}; run 01_generate_menus.py first.")
        self.style = (read_json(paths.asr_examples, {}) or {}).get("examples", [])
        self.state = read_json(self.state_path, {"next_batch": 1, "pending": None})
        self._load_progress()

    # ------------------------------------------------------------ progress

    def _load_progress(self) -> None:
        self.done_batches: set[str] = set()
        self.lang_turns: Counter = Counter()
        self.scenario_turns: Counter = Counter()
        self.menu_turns: Counter = Counter()
        self.seen_keys: set[str] = set()
        for conv in read_jsonl(self.conv_path):
            self.done_batches.add(conv["batch_id"])
            self._count(conv)
        for path in (self.rej_path, self.batch_path):
            for rec in read_jsonl(path):
                if rec.get("batch_id"):
                    self.done_batches.add(rec["batch_id"])

    def _count(self, conv: dict) -> None:
        for t in conv["turns"]:
            self.seen_keys.add(dedup_key(t["customer_said"], t["operator_recent"]))
            if t.get("duplicate"):
                continue
            self.lang_turns[conv["language"]] += 1
            self.scenario_turns[t["scenario"]] += 1
            self.menu_turns[conv["menu_id"]] += 1

    def remaining(self) -> dict[str, int]:
        target = self.args.target_per_language
        return {l: target - self.lang_turns[l] for l in LANGUAGES if self.lang_turns[l] < target}

    # ------------------------------------------------------------ planning

    def plan(self, number: int) -> dict:
        rng = random.Random(self.args.seed * 100003 + number)
        need = self.remaining()
        lang = max(need, key=lambda l: (need[l], rng.random()))
        own = [m for m in self.menus.values() if m.primary_language == lang]
        others = [m for m in self.menus.values() if m.primary_language != lang]
        pool = own
        if not own or (others and rng.random() < LINGUA_FRANCA.get(lang, 0) * (0.5 if own else 1)):
            pool = others or own
        menu = min(pool, key=lambda m: (self.menu_turns[m.menu_id], rng.random()))
        feasible = [s for s in SCENARIOS if self._feasible(s, menu)]
        specs = []
        planned = Counter()
        for j in range(self.args.convs_per_batch):
            weights = {s: 1.0 / (1 + self.scenario_turns[s] + 3 * planned[s]) for s in feasible}
            picks: list[str] = []
            want = rng.randint(2, 4)
            while len(picks) < want:
                s = rng.choices(list(weights), weights=list(weights.values()))[0]
                if s not in picks:
                    picks.append(s)
                    planned[s] += 1
            n_turns = rng.randint(max(3, len(picks)), 6)
            operator = "frequent" if set(picks) & OPERATOR_SCENARIOS else rng.choice(["none", "some", "some"])
            specs.append({"conv_id": f"b{number:05d}-c{j + 1}", "language": lang,
                          "script": SCRIPT_NAMES.get(lang, "Roman only, no Indic script"), "turns": n_turns,
                          "scenarios": picks, "noise": rng.choices(list(NOISE_WEIGHTS),
                                                                   weights=list(NOISE_WEIGHTS.values()))[0],
                          "operator_lines": operator})
        return {"batch_id": f"b{number:05d}", "menu_id": menu.menu_id, "language": lang, "specs": specs}

    @staticmethod
    def _feasible(scenario: str, menu) -> bool:
        """Only ask for what this menu can show: no weights on an egg cart."""
        if scenario == "weight_units":
            return any(i.unit in ("kg", "gram") for i in menu.items)
        if scenario in ("line_modifier", "per_unit_modifiers", "operator_yes_with_change"):
            return any(i.modifiers for i in menu.items)
        if scenario == "confusable_items":
            return bool(confusable_pairs(menu))
        return True

    def style_for(self, lang: str) -> list[dict]:
        rows = [e for e in self.style if e.get("language") in (lang, "english")]
        return rows or self.style[:2]

    # ------------------------------------------------------------ one batch

    def prompt(self, batch: dict) -> tuple[str, str]:
        menu = self.menus[batch["menu_id"]]
        return CONV_SYSTEM, conv_user(menu, batch["specs"], self.style_for(batch["language"]))

    def run_batch(self, batch: dict, llm: LLM) -> dict:
        system, user = self.prompt(batch)
        raw, provider = llm.call("conversations", system, user, temperature=1.0,
                                 max_tokens=self.args.max_output_tokens)
        return self.process(batch, raw, provider)

    def process(self, batch: dict, raw, provider: str, *, dry_run: bool = False) -> dict:
        """Check one batch's answer and append it (unless dry_run). Returns stats,
        plus per-conversation outcomes under "_outcomes" when dry_run."""
        menu = self.menus[batch["menu_id"]]
        convs = raw.get("conversations") if isinstance(raw, dict) else None
        by_id = {c.get("conv_id"): c for c in convs or [] if isinstance(c, dict)}
        accepted, rejected = [], []
        stats = Counter()
        for spec in batch["specs"]:
            base = {"batch_id": batch["batch_id"], "conv_id": spec["conv_id"], "menu_id": menu.menu_id,
                    "language": spec["language"], "provider": provider}
            conv = by_id.get(spec["conv_id"])
            if conv is None:
                rejected.append({**base, "reason": "missing", "detail": "conversation not returned", "raw": None})
                stats["missing"] += 1
                continue
            turns, err = check_conversation(conv, menu, spec["language"])
            if err:
                rejected.append({**base, "reason": err.code, "detail": err.detail, "kept_turns": len(turns),
                                 "raw": conv})
                stats[f"rejected:{err.code}"] += 1
            if not turns:
                continue
            for t in turns:
                key = dedup_key(t["customer_said"], t["operator_recent"])
                t["duplicate"] = key in self.seen_keys
                if not dry_run:
                    self.seen_keys.add(key)
            if all(t["duplicate"] for t in turns):
                rejected.append({**base, "reason": "all_duplicate", "detail": "every turn seen before", "raw": conv})
                stats["rejected:all_duplicate"] += 1
                continue
            record = {**base, "noise": spec["noise"], "scenarios_requested": spec["scenarios"], "turns": turns}
            accepted.append(record)
            stats["turns"] += sum(not t["duplicate"] for t in turns)
            stats["duplicate_turns"] += sum(t["duplicate"] for t in turns)
            stats["accepted"] += 1
        if dry_run:
            return {**stats, "_outcomes": [(r["conv_id"], r["reason"], r["detail"], r.get("kept_turns"))
                                           for r in rejected]}
        # Write order matters for resuming: any of these files marks the batch done.
        append_jsonl(self.conv_path, accepted)
        append_jsonl(self.rej_path, rejected)
        append_jsonl(self.batch_path, [{"batch_id": batch["batch_id"], "menu_id": menu.menu_id,
                                        "language": batch["language"], "provider": provider, **stats}])
        for conv in accepted:
            self._count(conv)
        return {"provider": provider, **stats}

    def save_state(self) -> None:
        write_json_atomic(self.state_path, self.state)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batches", type=int, default=0, help="batches to run now (0 = until targets are met)")
    ap.add_argument("--convs-per-batch", type=int, default=4)
    ap.add_argument("--target-per-language", type=int, default=650, help="accepted turns wanted per language")
    ap.add_argument("--max-output-tokens", type=int, default=24000)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")

    run = Run(args)
    llm = LLM("generate")
    print("Providers:", llm.describe())
    print(f"{len(run.menus)} menus; {sum(run.lang_turns.values())} turns so far; "
          f"next batch b{run.state['next_batch']:05d}")
    ran = 0
    while not args.batches or ran < args.batches:
        pending = run.state.get("pending")
        if pending and pending["batch_id"] in run.done_batches:
            pending = None  # finished before the checkpoint moved on
            run.state["next_batch"] = max(run.state["next_batch"], int(run.state["pending"]["batch_id"][1:]) + 1)
        if pending is None:
            if not run.remaining():
                print("Every language has reached its target.")
                break
            pending = run.plan(run.state["next_batch"])
            run.state["pending"] = pending
            run.save_state()  # checkpoint the plan before paying for it
        try:
            stats = run.run_batch(pending, llm)
        except QuotaExhausted as exc:
            print(f"\nStopped before {pending['batch_id']}: {exc}\nRe-run the same command to resume.")
            return 75
        run.done_batches.add(pending["batch_id"])
        run.state["next_batch"] = int(pending["batch_id"][1:]) + 1
        run.state["pending"] = None
        run.save_state()
        ran += 1
        print(f"{pending['batch_id']} {pending['menu_id']} {pending['language']:9} {dict(stats)}")
    print("Turns per language:", dict(sorted(run.lang_turns.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
