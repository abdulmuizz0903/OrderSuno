#!/usr/bin/env python3
"""Score a reducer on held-out menus and on real hand-labelled transcripts.

    # API baseline (free tier: keep --rpm at the model's limit)
    python 05_eval_reducer.py --backend gemini --model gemini-3.5-flash-lite --rpm 15 --name flash-lite
    # A fine-tuned checkpoint served by vLLM / llama.cpp / Ollama (OpenAI-compatible)
    python 05_eval_reducer.py --backend openai --base-url http://localhost:8000/v1 --model ordersuno-e2b --name e2b
    # A local checkpoint through transformers
    python 05_eval_reducer.py --backend hf --model ./outputs/e2b-lora-merged --name e2b-hf
    # Real transcripts too
    python 05_eval_reducer.py ... --real data/real_saaras_labelled.jsonl

--data defaults to out/dataset/test.jsonl (menus the model never saw).
--real takes one JSON object per line:
  {"menu_id": "m03", "current_order": [...], "operator_recent": [{"text", "seconds_ago"}],
   "customer_said": "...", "expected": {"lines": [...], "language": "..."}, "language": "hindi"}
with lines in the reducer's shape (new lines: "id": null).

Metrics, overall and per language / scenario / variant / source:
  exact_match   the whole order is right (same comparison as verification)
  line_f1       micro F1 over lines keyed by (kept id or new, item, quantity)
  modifier_acc  modifiers + per-unit modifiers right, among lines whose item matched
  off_menu_acc  whether the order has an off-menu line, and suggestion_acc for those lines
  language_acc, invalid_output rate, latency p50 / p95
Predictions are appended to out/eval/<name>.predictions.jsonl as they come,
so an interrupted run resumes without repeating calls.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import ValidationError

from lib.compare import compare
from lib.config import env, paths
from lib.llm import Provider, QuotaBook, _call_gemini, _call_openai, parse_json
from lib.menus import load_menus
from lib.reducer_format import system_message, user_message
from lib.schema import ReducerLine, ReducerOrder
from lib.store import append_jsonl, read_jsonl, write_json_atomic


def load_samples(args, menus) -> list[dict]:
    samples = []
    data = args.data or str(paths.out / "dataset" / "test.jsonl")
    for i, row in enumerate(read_jsonl(Path(data))):
        samples.append({"key": f"syn:{i}", "source": "synthetic", "messages": row["messages"][:-1],
                        "gold": json.loads(row["messages"][-1]["content"]), "meta": row["meta"],
                        "current_ids": {l["id"] for l in json.loads(row["messages"][-2]["content"])["current_order"]}
                        if row["messages"][-2]["role"] == "user" and row["messages"][-2]["content"].startswith("{")
                        else None})
    if args.real:
        for i, row in enumerate(read_jsonl(Path(args.real))):
            menu = menus[row["menu_id"]]
            current = [ReducerLine.model_validate({"confidence": 1.0, "suggestion": None, **l})
                       for l in row.get("current_order", [])]
            samples.append({"key": f"real:{i}", "source": "real",
                            "messages": [{"role": "system", "content": system_message(menu)},
                                         {"role": "user", "content": user_message(
                                             current, row.get("operator_recent", []), row["customer_said"])}],
                            "gold": row["expected"], "current_ids": {l.id for l in current},
                            "meta": {"menu_id": row["menu_id"], "conv_language": row.get("language", "unknown"),
                                     "language": row["expected"].get("language"), "scenario": row.get("scenario", "real"),
                                     "variant": "real"}})
    for s in samples:
        if s["current_ids"] is None:  # system folded into the user turn (--merge-system data)
            user = s["messages"][-1]["content"]
            s["current_ids"] = {l["id"] for l in json.loads(user[user.rindex("\n\n{") + 2:])["current_order"]}
    return samples[:args.limit] if args.limit else samples


class Backend:
    def __init__(self, args) -> None:
        self.args = args
        self.kind = args.backend
        self.quota = QuotaBook()
        if self.kind == "gemini":
            self.prov = Provider("gemini", args.model, args.rpm, api_key=env("GEMINI_API_KEY"))
        elif self.kind == "openai":
            self.prov = Provider("openai", args.model, args.rpm, base_url=args.base_url.rstrip("/"),
                                 api_key=args.api_key or env("FALLBACK_API_KEY"))
        elif self.kind == "hf":
            from transformers import AutoModelForCausalLM, AutoTokenizer
            self.tok = AutoTokenizer.from_pretrained(args.model)
            self.model = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype="auto", device_map="auto")

    def predict(self, sample: dict) -> str:
        msgs = sample["messages"]
        system = msgs[0]["content"] if msgs[0]["role"] == "system" else ""
        user = msgs[-1]["content"]
        if self.kind == "mock":  # gold back, slightly corrupted: tests the harness itself
            gold = json.loads(json.dumps(sample["gold"]))
            if zlib.crc32(sample["key"].encode()) % 7 == 0 and gold["lines"]:
                gold["lines"][0]["quantity"] += 1
            return json.dumps(gold, ensure_ascii=False)
        if self.kind in ("gemini", "openai"):
            for attempt in range(5):
                self.quota.wait_turn(self.prov)
                self.quota.spend(self.prov)
                try:
                    if self.kind == "gemini":
                        return _call_gemini(self.prov, system, user, 0.0, 2000, self.args.thinking)
                    return _call_openai(self.prov, system, user, 0.0, 2000)
                except Exception as exc:  # noqa: BLE001 - every failure is retried, then scored invalid
                    if "daily" in type(exc).__name__.lower() or "Fatal" in type(exc).__name__:
                        raise
                    time.sleep(2 ** attempt * 3)
            return ""
        prompt = self.tok.apply_chat_template(msgs, add_generation_prompt=True, enable_thinking=False,
                                              return_tensors="pt", return_dict=True).to(self.model.device)
        out = self.model.generate(**prompt, max_new_tokens=1024, do_sample=False)
        return self.tok.decode(out[0][prompt["input_ids"].shape[1]:], skip_special_tokens=True)


def _key(line: dict, current_ids: set) -> tuple:
    return ("kept:" + line["id"] if line.get("id") in current_ids else "new", line["menu_item_id"],
            round(float(line["quantity"]), 3))


def score(pred_text: str, gold: dict, current_ids: set) -> dict:
    try:
        pred = ReducerOrder.model_validate(parse_json(pred_text)).model_dump()
    except (ValidationError, Exception):
        pred = None
    g_lines = gold["lines"]
    g_off = any(l["menu_item_id"] is None for l in g_lines)
    if pred is None:
        return {"invalid": 1, "exact": 0, "tp": 0, "n_pred": 0, "n_gold": len(g_lines), "mod_ok": 0, "mod_n": 0,
                "off_ok": 0, "sugg_ok": 0, "sugg_n": int(g_off), "lang_ok": 0}
    p_lines = pred["lines"]
    exact = int(not compare(gold, pred, current_ids))
    g_keys, p_keys = Counter(_key(l, current_ids) for l in g_lines), Counter(_key(l, current_ids) for l in p_lines)
    tp = sum((g_keys & p_keys).values())
    mod_ok = mod_n = 0
    p_by = defaultdict(list)
    for l in p_lines:
        p_by[_key(l, current_ids)[:2]].append(l)
    sugg_ok = sugg_n = 0
    for g in g_lines:
        cands = p_by.get(_key(g, current_ids)[:2])
        if g["menu_item_id"] is None:
            sugg_n += 1
            sugg_ok += int(bool(cands) and (cands[0].get("suggestion") or "").lower() == (g.get("suggestion") or "").lower())
        if cands:
            p = cands.pop(0)
            mod_n += 1
            same_mods = sorted(p["modifiers"]) == sorted(g["modifiers"])
            pu = lambda l: sorted((round(x["count"], 3), sorted(x["modifiers"])) for x in l["per_unit_modifiers"])
            mod_ok += int(same_mods and pu(p) == pu(g))
    p_off = any(l["menu_item_id"] is None for l in p_lines)
    return {"invalid": 0, "exact": exact, "tp": tp, "n_pred": len(p_lines), "n_gold": len(g_lines),
            "mod_ok": mod_ok, "mod_n": mod_n, "off_ok": int(p_off == g_off), "sugg_ok": sugg_ok, "sugg_n": sugg_n,
            "lang_ok": int(pred["language"] == gold["language"])}


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    s = Counter()
    for r in rows:
        s.update({k: v for k, v in r["score"].items()})
    prec = s["tp"] / s["n_pred"] if s["n_pred"] else 0.0
    rec = s["tp"] / s["n_gold"] if s["n_gold"] else 0.0
    lat = sorted(r["latency_ms"] for r in rows)
    return {"n": n, "exact_match": round(s["exact"] / n, 4),
            "line_f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "line_precision": round(prec, 4), "line_recall": round(rec, 4),
            "modifier_acc": round(s["mod_ok"] / s["mod_n"], 4) if s["mod_n"] else None,
            "off_menu_acc": round(s["off_ok"] / n, 4),
            "suggestion_acc": round(s["sugg_ok"] / s["sugg_n"], 4) if s["sugg_n"] else None,
            "language_acc": round(s["lang_ok"] / n, 4), "invalid_rate": round(s["invalid"] / n, 4),
            "latency_p50_ms": lat[n // 2], "latency_p95_ms": lat[min(n - 1, int(0.95 * n))]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["gemini", "openai", "hf", "mock"], required=True)
    ap.add_argument("--model", default="")
    ap.add_argument("--base-url", default="")
    ap.add_argument("--api-key", default="")
    ap.add_argument("--rpm", type=float, default=15)
    ap.add_argument("--thinking", default="minimal", help="Gemini thinking level (the server uses minimal)")
    ap.add_argument("--data", default="")
    ap.add_argument("--real", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--name", default="")
    args = ap.parse_args()

    name = args.name or f"{args.backend}-{(args.model or 'mock').replace('/', '_')}"
    out_dir = paths.stage("eval")
    pred_path = out_dir / f"{name}.predictions.jsonl"
    menus = load_menus()
    samples = load_samples(args, menus)
    done = {r["key"]: r for r in read_jsonl(pred_path)}
    backend = Backend(args)
    todo = [s for s in samples if s["key"] not in done]
    print(f"{len(samples)} samples, {len(done)} already scored, {len(todo)} to run ({name})")
    try:
        for i, s in enumerate(todo, 1):
            t0 = time.perf_counter()
            text = backend.predict(s)
            ms = int((time.perf_counter() - t0) * 1000)
            row = {"key": s["key"], "meta": s["meta"], "source": s["source"], "prediction": text, "latency_ms": ms,
                   "score": score(text, s["gold"], s["current_ids"])}
            append_jsonl(pred_path, [row])
            done[s["key"]] = row
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}")
    except Exception as exc:  # quota or a dead server: keep what we have, report it
        print(f"Stopped early: {str(exc)[:200]}. Re-run the same command to continue.")
    rows = [done[s["key"]] for s in samples if s["key"] in done]
    report = {"name": name, "overall": summarize(rows)}
    for field in ("source", "conv_language", "scenario", "variant"):
        groups = defaultdict(list)
        for r in rows:
            groups[r["source"] if field == "source" else r["meta"].get(field, "?")].append(r)
        report[f"by_{field}"] = {k: summarize(v) for k, v in sorted(groups.items())}
    write_json_atomic(out_dir / f"{name}.report.json", report)
    print(json.dumps({"overall": report["overall"], "by_source": report["by_source"]}, indent=1))
    print(f"Full report: {out_dir / f'{name}.report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
