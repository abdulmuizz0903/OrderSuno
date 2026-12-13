#!/usr/bin/env python3
"""Prompt A: add shop menus until every language has enough of them.

    python 01_generate_menus.py --append                 # top up to 3 menus per language, 2 english
    python 01_generate_menus.py --append --max-new 4     # at most 4 new menus this run

Without --append it does nothing when data/menus.json already has menus.
Each accepted menu is written to data/menus.json at once (atomic replace), so
the deficit is recomputed from that file on every run: re-running resumes.
Rejected attempts go to out/menus/rejected_menus.jsonl with the reason.
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
from collections import Counter

from lib.config import paths
from lib.llm import LLM, QuotaExhausted
from lib.menus import check_menu, confusable_pairs, load_raw, save_raw
from lib.prompts import MENU_SYSTEM, menu_user
from lib.schema import LANGUAGES
from lib.store import append_jsonl
from lib.validate import Invalid

log = logging.getLogger("menus")

REGIONS = {
    "hindi": ["Varanasi, Uttar Pradesh", "Patna, Bihar", "Kanpur, Uttar Pradesh", "Dehradun, Uttarakhand",
              "Ranchi, Jharkhand", "Gwalior, Madhya Pradesh"],
    "marathi": ["Nagpur, Maharashtra", "Nashik, Maharashtra", "Kolhapur, Maharashtra", "Aurangabad, Maharashtra"],
    "bengali": ["Howrah, West Bengal", "Durgapur, West Bengal", "Agartala, Tripura"],
    "tamil": ["Madurai, Tamil Nadu", "Tiruchirappalli, Tamil Nadu", "Salem, Tamil Nadu", "Puducherry, Puducherry"],
    "telugu": ["Visakhapatnam, Andhra Pradesh", "Warangal, Telangana", "Guntur, Andhra Pradesh",
               "Tirupati, Andhra Pradesh"],
    "kannada": ["Mysuru, Karnataka", "Hubballi, Karnataka", "Mangaluru, Karnataka", "Belagavi, Karnataka"],
    "malayalam": ["Thiruvananthapuram, Kerala", "Thrissur, Kerala", "Kannur, Kerala"],
    "gujarati": ["Surat, Gujarat", "Rajkot, Gujarat", "Vadodara, Gujarat", "Bhavnagar, Gujarat"],
    "punjabi": ["Ludhiana, Punjab", "Jalandhar, Punjab", "Patiala, Punjab"],
    "odia": ["Cuttack, Odisha", "Puri, Odisha", "Sambalpur, Odisha", "Berhampur, Odisha"],
    "assamese": ["Jorhat, Assam", "Dibrugarh, Assam", "Tezpur, Assam", "Silchar, Assam"],
    "urdu": ["Old Hyderabad, Telangana", "Aligarh, Uttar Pradesh", "Srinagar, Jammu and Kashmir", "Bhopal old city, Madhya Pradesh"],
    "english": ["Bengaluru, Karnataka", "Gurugram, Haryana", "Pune, Maharashtra", "Hyderabad, Telangana"],
}
SHOP_TYPES = [
    "tiffin centre", "chai stall", "juice and lassi bar", "kirana store (sold by weight)", "sweet shop",
    "chaat stall", "biryani counter", "dosa and idli stall", "bakery", "momo and fast food stall",
    "college canteen", "highway dhaba", "office cafeteria counter", "breakfast stall", "meals mess",
    "fish fry stall", "snacks and farsan shop", "pani puri cart", "egg and omelette cart",
    "dry fruits and spices store (sold by weight)", "railway station food stall",
]


def next_menu_id(menus: list[dict]) -> str:
    nums = [int(m["menu_id"][1:]) for m in menus if m["menu_id"][1:].isdigit()]
    return f"m{max(nums, default=0) + 1:02d}"


def deficits(menus: list[dict], per_language: int, english: int) -> list[str]:
    have = Counter(m["primary_language"] for m in menus)
    want = {lang: (english if lang == "english" else per_language) for lang in LANGUAGES}
    slots = []
    for lang in sorted(LANGUAGES, key=lambda l: have[l] - want[l]):  # biggest gap first
        slots += [lang] * max(0, want[lang] - have[lang])
    return slots


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--append", action="store_true", help="add menus to an existing menus.json")
    ap.add_argument("--per-language", type=int, default=3, help="target menus per Indic language")
    ap.add_argument("--english", type=int, default=2, help="target Indian-English menus")
    ap.add_argument("--max-new", type=int, default=0, help="stop after this many new menus (0 = no limit)")
    ap.add_argument("--tries", type=int, default=3, help="attempts per slot before skipping it")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")

    menus = load_raw()
    if menus and not args.append:
        print(f"{paths.menus} already has {len(menus)} menus; pass --append to add more.")
        return 0
    slots = deficits(menus, args.per_language, args.english)
    if args.max_new:
        slots = slots[:args.max_new]
    if not slots:
        print("Every language already has its target number of menus.")
        return 0
    print(f"Adding {len(slots)} menus: {dict(Counter(slots))}")
    llm = LLM("generate")
    print("Providers:", llm.describe())
    rng = random.Random(args.seed + len(menus))
    rejected = paths.stage("menus") / "rejected_menus.jsonl"

    added = 0
    for lang in slots:
        used_regions = {m["region"] for m in menus}
        used_shops = {m["shop_type"] for m in menus if m["primary_language"] == lang}
        regions = [r for r in REGIONS[lang] if r not in used_regions] or REGIONS[lang]
        shops = [s for s in SHOP_TYPES if s not in used_shops]
        avoid = sorted({i["name"] for m in menus if m["primary_language"] == lang for i in m["items"]})
        for attempt in range(args.tries):
            menu_id = next_menu_id(menus)
            region, shop = rng.choice(regions), rng.choice(shops)
            try:
                raw, provider = llm.call("menu", MENU_SYSTEM, menu_user(menu_id, lang, region, shop, avoid),
                                         temperature=1.0, max_tokens=8000)
            except QuotaExhausted as exc:
                print(f"\nStopped: {exc}\nAdded {added} menus. Re-run the same command to continue.")
                return 75
            try:
                if not isinstance(raw, dict):
                    raise Invalid("not_object", type(raw).__name__)
                raw.update(menu_id=menu_id, primary_language=lang)  # never trust the echo
                menu = check_menu(raw, {m["menu_id"] for m in menus})
            except Invalid as exc:
                log.warning("%s (%s) rejected: %s", menu_id, lang, exc)
                append_jsonl(rejected, [{"menu_id": menu_id, "language": lang, "provider": provider,
                                         "reason": exc.code, "detail": exc.detail, "raw": raw}])
                continue
            menus.append(menu.model_dump())
            save_raw(menus)
            added += 1
            print(f"  + {menu_id} {lang:9} {shop} in {region}: {len(menu.items)} items, "
                  f"{len(confusable_pairs(menu))} confusable pairs ({provider})")
            break
        else:
            print(f"  ! skipped a {lang} menu after {args.tries} rejected attempts")
    print(f"Done: {added} new menus, {len(menus)} in total.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
