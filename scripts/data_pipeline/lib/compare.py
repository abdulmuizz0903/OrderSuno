"""Order comparison shared by verification (B vs C) and evaluation (model vs gold).

Kept lines are matched by id; new lines (null id, or an id not in the
current order) are matched by content, since their numbering is the
server's job. Content = item, quantity, modifiers, per-unit modifiers and,
for off-menu lines, the suggestion. Confidence, heard_as and language are
not part of it.
"""

from __future__ import annotations

from collections import Counter


def signature(line: dict) -> tuple:
    pu = tuple(sorted((round(p["count"], 3), tuple(sorted(p["modifiers"]))) for p in line["per_unit_modifiers"]))
    sugg = line.get("suggestion") if line["menu_item_id"] is None else None
    return (line["menu_item_id"], round(float(line["quantity"]), 3), tuple(sorted(line["modifiers"])), pu,
            (sugg or "").lower() or None)


def compare(b: dict, c: dict, prev_ids: set[str]) -> list[str]:
    """Differences between B's and C's order_after; [] means they agree."""
    diffs = []
    b_kept = {l["id"]: l for l in b["lines"] if l["id"] in prev_ids}
    c_kept = {l["id"]: l for l in c["lines"] if l["id"] in prev_ids}
    for lid in sorted(set(b_kept) | set(c_kept)):
        if lid not in c_kept:
            diffs.append(f"{lid}: kept by B, removed by C")
        elif lid not in b_kept:
            diffs.append(f"{lid}: removed by B, kept by C")
        elif signature(b_kept[lid]) != signature(c_kept[lid]):
            diffs.append(f"{lid}: B {signature(b_kept[lid])} vs C {signature(c_kept[lid])}")
    b_new = Counter(signature(l) for l in b["lines"] if l["id"] not in prev_ids)
    c_new = Counter(signature(l) for l in c["lines"] if l["id"] not in prev_ids)
    if b_new != c_new:
        diffs.append(f"new lines: B {sorted(b_new.elements())} vs C {sorted(c_new.elements())}")
    return diffs
