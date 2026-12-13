#!/usr/bin/env python3
"""Package verified turns as Gemma 4 E2B chat data, with a whole-menu test split.

    python 04_build_gemma4_dataset.py
    python 04_build_gemma4_dataset.py --test-menus m03,m08,m14,m19,m22 --tokenizer google/gemma-4-E2B-it

Only turns the verifier agreed with (and that are not duplicates) are used.

Split: 5-6 whole menus, from different languages and regions, are held out as
test.jsonl; no menu appears in both files. Only languages with at least two
menus give a test menu, so every language stays in training. The choice is
saved in out/dataset/split.json and reused on later builds, so the test set
stays put while the data grows.

ASR variants are made in code from a sample and stay in that sample's split:
- ~25% Roman: Saaras `translit`-style colloquial Roman for every Indic word
  (customer_said, operator_recent and heard_as alike); language becomes
  english because no Indic script is left.
- ~5% Whisper: simple orders as the local Whisper fallback writes them
  (language "en"): Roman Hinglish with sentence case, punctuation and the odd
  number word; pure English when the conversation was English.
A variant whose label no longer passes the code checks is dropped.

Each line of train.jsonl / test.jsonl:
  {"messages": [{"role": "system", ...}, {"role": "user", ...}, {"role": "assistant", ...}], "meta": {...}}
The system message is the reducer prompt plus the price-free menu, the user
message is the reducer's JSON input, the assistant message is the order. All
three are built by lib/reducer_format.py exactly as the server builds them.
For Unsloth: apply the chat template with enable_thinking=False.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict

from lib.config import paths
from lib.menus import load_menus
from lib.reducer_format import system_message, target_message, user_message
from lib.schema import ReducerLine, ReducerOrder, has_indic
from lib.store import read_json, read_jsonl, write_json_atomic
from lib.translit import Transliterator
from lib.validate import Invalid, check_order, expected_languages

SIMPLE_SCENARIOS = {"single_item", "multi_item", "additive_more", "quantity_overwrite", "verb_number",
                    "confusable_items", "line_modifier"}
NUMBER_WORDS = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six"}


# ---------------------------------------------------------------- split

def choose_test_menus(menus, n: int, seed: int) -> list[str]:
    by_lang = defaultdict(list)
    for m in menus.values():
        by_lang[m.primary_language].append(m)
    rng = random.Random(seed)
    langs = [l for l, ms in by_lang.items() if len(ms) >= 2]
    rng.shuffle(langs)
    langs.sort(key=lambda l: -len(by_lang[l]))  # most-covered languages first, ties shuffled
    chosen, regions = [], set()
    for lang in langs:
        if len(chosen) >= n:
            break
        options = [m for m in by_lang[lang] if m.region.split(",")[-1].strip() not in regions]
        if not options:
            continue
        pick = rng.choice(options)
        chosen.append(pick.menu_id)
        regions.add(pick.region.split(",")[-1].strip())
    return sorted(chosen)


# ---------------------------------------------------------------- transcript cleanup

_ID_HYPHEN = re.compile(r"(?<=[a-z])-(?=[a-z])")


def clean_turn(turn: dict) -> dict:
    """ASR never writes menu ids: "bun-maska" -> "bun maska". Applied to everything the
    model reads or writes as speech (Parle-G and other capitalised names are untouched)."""
    out = json.loads(json.dumps(turn))
    fix = lambda text: _ID_HYPHEN.sub(" ", text)
    out["customer_said"] = fix(out["customer_said"])
    for o in out["operator_recent"]:
        o["text"] = fix(o["text"])
    for l in out["current_order"] + out["target"]["lines"]:
        l["heard_as"] = fix(l["heard_as"])
    return out


# ---------------------------------------------------------------- variants

def _lines(raw: list[dict]) -> list[ReducerLine]:
    return [ReducerLine.model_validate(l) for l in raw]


def roman_variant(turn: dict, seed: int) -> dict | None:
    texts = [turn["customer_said"], *(o["text"] for o in turn["operator_recent"]),
             *(l["heard_as"] for l in turn["current_order"]), *(l["heard_as"] for l in turn["target"]["lines"])]
    if not any(has_indic(t) for t in texts):
        return None
    tr = Transliterator(seed)
    out = json.loads(json.dumps(turn))
    out["customer_said"] = tr.text(turn["customer_said"])
    for o in out["operator_recent"]:
        o["text"] = tr.text(o["text"])
    for l in out["current_order"] + out["target"]["lines"]:
        l["heard_as"] = tr.text(l["heard_as"])
    if has_indic(out["customer_said"]):
        return None
    out["target"]["language"] = "english"
    return out


def whisper_variant(turn: dict, seed: int) -> dict | None:
    rng = random.Random(seed)
    base = roman_variant(turn, seed) or json.loads(json.dumps(turn))
    text = base["customer_said"].strip()
    if not text or has_indic(text):
        return None
    words = text.split()
    words = [NUMBER_WORDS.get(w, w) if rng.random() < 0.35 else w for w in words]
    text = " ".join(words)
    text = text[0].upper() + text[1:]
    if text[-1] not in ".?!":
        text += rng.choice([".", ".", ".", "?"])
    base["customer_said"] = text
    base["target"]["language"] = "english"
    return base


def label_ok(turn: dict, menu) -> bool:
    try:
        order = ReducerOrder.model_validate(turn["target"])
        if order.language not in expected_languages(turn["customer_said"]):
            return False
        check_order(order, menu, turn["customer_said"])
        return True
    except (Invalid, ValueError):
        return False


# ---------------------------------------------------------------- packaging

def sample(turn: dict, conv: dict, menu, variant: str, split: str, merge_system: bool) -> dict:
    system = system_message(menu)
    user = user_message(_lines(turn["current_order"]), turn["operator_recent"], turn["customer_said"])
    assistant = target_message(ReducerOrder.model_validate(turn["target"]))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user},
                {"role": "assistant", "content": assistant}]
    if merge_system:  # for chat templates without a system role
        messages = [{"role": "user", "content": system + "\n\n" + user}, messages[2]]
    return {"messages": messages, "meta": {
        "conv_id": conv["conv_id"], "turn_index": turn["turn_index"], "menu_id": conv["menu_id"],
        "conv_language": conv["language"], "language": turn["target"]["language"], "scenario": turn["scenario"],
        "noise": conv.get("noise"), "variant": variant, "split": split}}


class TokenCounter:
    def __init__(self, name: str | None) -> None:
        self.tok = None
        self.exact = False
        if name:
            try:
                from transformers import AutoTokenizer
                self.tok = AutoTokenizer.from_pretrained(name)
                self.exact = True
            except Exception as exc:
                print(f"Tokenizer {name} unavailable ({str(exc)[:100]}); using an estimate.")

    def count(self, messages: list[dict]) -> int:
        if self.tok is not None:
            try:
                return len(self.tok.apply_chat_template(messages, tokenize=True, enable_thinking=False))
            except Exception:
                return sum(len(self.tok.encode(m["content"])) for m in messages)
        # Rough: ~3.5 chars per token for Roman/JSON, ~1.5 for Indic script.
        text = "".join(m["content"] for m in messages)
        ascii_chars = sum(c.isascii() for c in text)
        return int(ascii_chars / 3.5 + (len(text) - ascii_chars) / 1.5)


def pct(values: list[int], q: float) -> int:
    if not values:
        return 0
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test-menus", default="", help="comma-separated menu ids to hold out (default: chosen once)")
    ap.add_argument("--n-test-menus", type=int, default=6)
    ap.add_argument("--roman-share", type=float, default=0.25)
    ap.add_argument("--whisper-share", type=float, default=0.05)
    ap.add_argument("--merge-system", action="store_true", help="fold the system prompt into the user turn")
    ap.add_argument("--tokenizer", default="", help="HF tokenizer id for exact token counts (needs transformers)")
    ap.add_argument("--include-unverified", action="store_true",
                    help="use code-checked turns that were not verified yet (for dry runs only)")
    ap.add_argument("--seed", type=int, default=21)
    args = ap.parse_args()

    out_dir = paths.stage("dataset")
    menus = load_menus()
    convs = list(read_jsonl(paths.out / "conversations" / "conversations.jsonl"))
    verdicts = {(v["conv_id"], v["turn_index"]): v["status"] for v in read_jsonl(paths.out / "verify" / "verdicts.jsonl")
                if v["status"] != "error"}
    for r in read_jsonl(paths.out / "verify" / "review_turns.jsonl"):
        verdicts.setdefault((r["conv_id"], r["turn_index"]), r["status"])

    split_path = out_dir / "split.json"
    saved = read_json(split_path, {})
    if args.test_menus:
        test_menus = sorted(m.strip() for m in args.test_menus.split(",") if m.strip())
    elif saved.get("test_menus"):
        test_menus = saved["test_menus"]
    else:
        test_menus = choose_test_menus(menus, args.n_test_menus, args.seed)
    unknown = set(test_menus) - set(menus)
    if unknown:
        raise SystemExit(f"Unknown test menus: {sorted(unknown)}")
    write_json_atomic(split_path, {"test_menus": test_menus,
                                   "test_languages": sorted({menus[m].primary_language for m in test_menus})})

    def usable(conv, turn) -> bool:
        status = verdicts.get((conv["conv_id"], turn["turn_index"]))
        return not turn.get("duplicate") and (status == "agree" or (args.include_unverified and status is None))

    # The Whisper share is of all samples, drawn only from simple orders.
    eligible = [(c, t) for c in convs if c["menu_id"] in menus for t in c["turns"] if usable(c, t)]
    simple = sum(t["scenario"] in SIMPLE_SCENARIOS for _, t in eligible)
    whisper_p = min(1.0, args.whisper_share * len(eligible) / simple) if simple else 0.0

    rng = random.Random(args.seed)
    rows = {"train": [], "test": []}
    dropped = Counter()
    for conv in convs:
        menu = menus.get(conv["menu_id"])
        if menu is None:
            dropped["menu_missing"] += len(conv["turns"])
            continue
        split = "test" if conv["menu_id"] in test_menus else "train"
        for turn in conv["turns"]:
            turn = clean_turn(turn)
            status = verdicts.get((conv["conv_id"], turn["turn_index"]))
            if turn.get("duplicate"):
                dropped["duplicate"] += 1
                continue
            if status != "agree" and not (args.include_unverified and status is None):
                dropped[f"verify:{status or 'not_verified'}"] += 1
                continue
            rows[split].append(sample(turn, conv, menu, "codemix", split, args.merge_system))
            seed = rng.randrange(1 << 30)
            if rng.random() < args.roman_share:
                var = roman_variant(turn, seed)
                if var and label_ok(var, menu):
                    rows[split].append(sample(var, conv, menu, "translit", split, args.merge_system))
                elif var:
                    dropped["variant_label_failed"] += 1
            if turn["scenario"] in SIMPLE_SCENARIOS and rng.random() < whisper_p:
                var = whisper_variant(turn, seed + 1)
                if var and label_ok(var, menu):
                    rows[split].append(sample(var, conv, menu, "whisper", split, args.merge_system))
                elif var:
                    dropped["variant_label_failed"] += 1

    for split, items in rows.items():
        random.Random(args.seed + len(split)).shuffle(items)
        with open(out_dir / f"{split}.jsonl", "w", encoding="utf-8") as fh:
            for row in items:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------ report
    tokens = TokenCounter(args.tokenizer or None)
    lengths = [tokens.count(r["messages"]) for split in rows for r in rows[split]]
    batches = list(read_jsonl(paths.out / "conversations" / "batches.jsonl"))
    gen = Counter()
    for b in batches:
        for k, v in b.items():
            if isinstance(v, int):
                gen[k] += v
    rejected_reasons = Counter(r["reason"] for r in read_jsonl(paths.out / "conversations" / "rejected_conversations.jsonl"))
    vstats = Counter(verdicts.values())
    requested = sum(b.get("accepted", 0) for b in batches) + sum(rejected_reasons.values())
    report = {
        "files": {s: str(out_dir / f"{s}.jsonl") for s in rows},
        "samples": {s: len(v) for s, v in rows.items()},
        "test_menus": test_menus,
        "train_test_menu_overlap": sorted({r["meta"]["menu_id"] for r in rows["train"]} & set(test_menus)),
        "per_language": {s: dict(sorted(Counter(r["meta"]["conv_language"] for r in v).items())) for s, v in rows.items()},
        "per_target_language": {s: dict(sorted(Counter(r["meta"]["language"] for r in v).items())) for s, v in rows.items()},
        "per_scenario": {s: dict(sorted(Counter(r["meta"]["scenario"] for r in v).items())) for s, v in rows.items()},
        "per_variant": {s: dict(Counter(r["meta"]["variant"] for r in v)) for s, v in rows.items()},
        "generation": {"batches": len(batches), "conversations_accepted": gen.get("accepted", 0),
                       "turns_accepted": gen.get("turns", 0), "duplicate_turns": gen.get("duplicate_turns", 0),
                       "conversation_pass_rate": round(gen.get("accepted", 0) / requested, 3) if requested else None,
                       "rejections": dict(rejected_reasons.most_common())},
        "verification": {**dict(vstats), "agree_rate": round(vstats["agree"] / sum(vstats.values()), 3)
                         if vstats else None},
        "dropped_turns": dict(dropped),
        "tokens": {"exact": tokens.exact, "p50": pct(lengths, 0.5), "p95": pct(lengths, 0.95),
                   "max": max(lengths, default=0)},
    }
    write_json_atomic(out_dir / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if report["train_test_menu_overlap"]:
        print("ERROR: a test menu leaked into train")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
