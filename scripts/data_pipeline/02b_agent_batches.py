#!/usr/bin/env python3
"""Prompt B written by coding agents instead of an API: plan, check, ingest.

    python 02b_agent_batches.py plan --batches 40 --convs-per-batch 8   # writes out/agent_tasks/aNNNNN.json
    python 02b_agent_batches.py check a00001                           # validates aNNNNN.out.json, writes nothing
    python 02b_agent_batches.py ingest                                  # appends every finished, unseen batch
    python 02b_agent_batches.py status

A task file holds everything an agent needs: the Prompt B system text and
the request (menu, style examples, conversations to write). The agent writes
{"conversations": [...]} to the task's out_path and can run `check` on it to
see exactly which code checks fail before it hands it in. `ingest` runs the
same checks, deduplication and bookkeeping as 02_generate_conversations.py
and appends to the same conversations.jsonl, so both sources mix freely.
Agents never write the dataset file themselves: parallel appends would race.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from importlib import util
from pathlib import Path

from lib.config import paths
from lib.store import read_json, write_json_atomic

_spec = util.spec_from_file_location("gen", Path(__file__).with_name("02_generate_conversations.py"))
gen = util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

TASK_DIR = paths.stage("agent_tasks")


def _run(args) -> "gen.Run":
    ns = argparse.Namespace(target_per_language=getattr(args, "target_per_language", 650),
                            convs_per_batch=getattr(args, "convs_per_batch", 8), seed=getattr(args, "seed", 29),
                            max_output_tokens=0, batches=0)
    return gen.Run(ns)


def _tasks() -> list[Path]:
    return sorted(p for p in TASK_DIR.glob("*.json") if not p.name.endswith(".out.json"))


def _out(task: Path) -> Path:
    return task.with_name(task.stem + ".out.json")


def plan(args) -> int:
    run = _run(args)
    # Count batches already planned but not ingested, so a new wave fills other gaps.
    nums = [0]
    for t in _tasks():
        nums.append(int(t.stem[len(args.prefix):]) if t.stem.startswith(args.prefix) else 0)
        task = read_json(t)
        if task["batch"]["batch_id"] in run.done_batches:
            continue
        for spec in task["batch"]["specs"]:
            run.lang_turns[spec["language"]] += spec["turns"] * 0.9
            for s in spec["scenarios"]:
                run.scenario_turns[s] += 1
        run.menu_turns[task["batch"]["menu_id"]] += sum(s["turns"] for s in task["batch"]["specs"])
    n = max(nums) + 1
    made = []
    for _ in range(args.batches):
        if not run.remaining():
            break
        batch = run.plan(n)
        batch["batch_id"] = f"{args.prefix}{n:05d}"
        for j, spec in enumerate(batch["specs"]):
            spec["conv_id"] = f"{batch['batch_id']}-c{j + 1}"
        system, user = run.prompt(batch)
        path = TASK_DIR / f"{batch['batch_id']}.json"
        write_json_atomic(path, {"batch": batch, "out_path": str(_out(path)), "system": system,
                                 "request": json.loads(user)})
        for spec in batch["specs"]:
            run.lang_turns[spec["language"]] += spec["turns"] * 0.9
            for s in spec["scenarios"]:
                run.scenario_turns[s] += 1
        run.menu_turns[batch["menu_id"]] += sum(s["turns"] for s in batch["specs"])
        made.append(f"{batch['batch_id']}:{batch['language']}:{batch['menu_id']}")
        n += 1
    print(f"Planned {len(made)} batches in {TASK_DIR}:")
    print("  " + " ".join(made))
    return 0


def check(args) -> int:
    run = _run(args)
    task_path = TASK_DIR / f"{args.batch_id}.json"
    task = read_json(task_path)
    out = _out(task_path)
    if not out.exists():
        print(f"FAIL: {out} does not exist yet")
        return 1
    try:
        raw = json.loads(out.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"FAIL: {out} is not valid JSON: {exc}")
        return 1
    stats = run.process(task["batch"], raw, "check", dry_run=True)
    outcomes = stats.pop("_outcomes")
    wanted = len(task["batch"]["specs"])
    print(f"{args.batch_id}: {stats.get('accepted', 0)}/{wanted} conversations accepted, "
          f"{stats.get('turns', 0)} turns, {stats.get('duplicate_turns', 0)} duplicate turns")
    for conv_id, reason, detail, kept in outcomes:
        print(f"  {conv_id}: {reason}: {detail} (turns kept before it: {kept})")
    warnings = variety_warnings(raw)
    for w in warnings:
        print("  VARIETY:", w)
    ok = stats.get("accepted", 0) == wanted and not outcomes and not warnings
    print("OK" if ok else "Fix the conversations above and run check again.")
    return 0 if ok else 2


def variety_warnings(raw) -> list[str]:
    """Signs of templated writing: many turns opening alike, or one sentence frame reused."""
    import re
    said = [t.get("customer_said", "") for c in (raw.get("conversations") or []) for t in c.get("turns", [])
            if isinstance(t, dict)]
    if len(said) < 10:
        return []
    out = []
    norm = [re.sub(r"\d+(\.\d+)?", "#", s.lower()).split() for s in said]
    openers = Counter(" ".join(w[:2]) for w in norm if len(w) >= 2)
    top, n = openers.most_common(1)[0] if openers else ("", 0)
    if n / len(said) > 0.2:
        out.append(f"{n}/{len(said)} turns open with '{top}'; vary how customers start")
    frames = Counter(f for f in (" ".join(w if w == "#" or len(w) <= 3 else "_" for w in ws)
                                 for ws in norm if len(ws) >= 3) if set(f.split()) - {"_"})
    frame, m = frames.most_common(1)[0] if frames else ("", 0)
    if m >= 4 and m / len(said) > 0.12:
        out.append(f"{m} turns share the sentence shape '{frame}'; rewrite some in different words")
    lengths = [len(ws) for ws in norm]
    if max(lengths) - min(lengths) < 4:
        out.append("utterances are all about the same length; mix very short replies and longer rambling ones")
    return out


def ingest(args) -> int:
    run = _run(args)
    total = Counter()
    for task_path in _tasks():
        task = read_json(task_path)
        batch = task["batch"]
        out = _out(task_path)
        if batch["batch_id"] in run.done_batches or not out.exists():
            continue
        try:
            raw = json.loads(out.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print(f"{batch['batch_id']}: not valid JSON, skipped")
            continue
        stats = run.process(batch, raw, f"agent:{args.model}")
        run.done_batches.add(batch["batch_id"])
        total.update({k: v for k, v in stats.items() if isinstance(v, int)})
        print(f"{batch['batch_id']} {batch['menu_id']} {batch['language']:9} {dict(stats)}")
    print("Ingested:", dict(total))
    print("Turns per language:", dict(sorted(run.lang_turns.items())))
    return 0


def status(args) -> int:
    run = _run(args)
    tasks = _tasks()
    done = sum(read_json(t)["batch"]["batch_id"] in run.done_batches for t in tasks)
    answered = sum(_out(t).exists() for t in tasks)
    print(f"tasks {len(tasks)}, answered {answered}, ingested {done}")
    print("turns per language:", dict(sorted(run.lang_turns.items())), "| total", sum(run.lang_turns.values()))
    print("still needed:", run.remaining())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--batches", type=int, default=10)
    p.add_argument("--convs-per-batch", type=int, default=8)
    p.add_argument("--target-per-language", type=int, default=650)
    p.add_argument("--prefix", default="a")
    p.add_argument("--seed", type=int, default=29)
    c = sub.add_parser("check")
    c.add_argument("batch_id")
    i = sub.add_parser("ingest")
    i.add_argument("--model", default="agent", help="label stored as the provider, e.g. the model the agents used")
    sub.add_parser("status")
    args = ap.parse_args()
    return {"plan": plan, "check": check, "ingest": ingest, "status": status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
