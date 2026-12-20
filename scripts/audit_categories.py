"""Before/after audit of the catalog fixes.

Compares the frozen pre-fix classifier (scripts/legacy_catalog_v0.py) with the
current one (src/catalog.py) on the same CSV, and checks the specific rules:
  - "Polo T-shirt" is topwear
  - "Shoe Liners" is accessory
  - no shirt-family item is bottomwear
  - kids items never reach adult requests
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import catalog as new  # noqa: E402
import legacy_catalog_v0 as old  # noqa: E402
from shortlist import GENDER_POOL  # noqa: E402
from catalog import SHIRT_FAMILY_RE  # noqa: E402


def main() -> None:
    before, old_report = old.load_catalog()
    after, new_report = new.load_catalog()
    old_by_id = {p.id: p for p in before}
    new_by_id = {p.id: p for p in after}

    print("=== Category counts: before -> after ===")
    cats = sorted(set(old.CATEGORIES) | set(new.CATEGORIES))
    b_counts = Counter(p.category for p in before)
    a_counts = Counter(p.category for p in after)
    print(f"  {'category':<12} {'before':>8} {'after':>8}")
    for cat in cats:
        print(f"  {cat:<12} {b_counts.get(cat, 0):>8} {a_counts.get(cat, 0):>8}")
    print(f"  {'total':<12} {len(before):>8} {len(after):>8}")
    print(f"\n  before: kept {old_report.kept}, no category {old_report.uncategorised}")
    print(f"  after:  kept {new_report.kept}, no category {new_report.uncategorised}, "
          f"non-fashion excluded {new_report.dropped_non_fashion}, "
          f"categorised from description {new_report.categorised_from_description}")

    dropped = [old_by_id[i] for i in old_by_id if i not in new_by_id]
    print(f"\n  items removed by the fix: {len(dropped)}")
    for p in dropped[:6]:
        print(f"    - {p.name}  (was {p.category})")

    changed = [
        (old_by_id[i], new_by_id[i])
        for i in old_by_id
        if i in new_by_id and old_by_id[i].category != new_by_id[i].category
    ]
    print(f"\n=== Category changes: {len(changed)} items ===")
    print("Pairs changed (before -> after):", dict(Counter((a.category, b.category) for a, b in changed)))
    print("\n10 examples:")
    for a, b in changed[:10]:
        print(f"  {a.category:>10} -> {b.category:<10}  {b.name}")

    print("\n=== Rule checks (after the fix) ===")
    polo = [p for p in after if "polo" in p.name.lower() and "t-shirt" in p.name.lower() and "dress" not in p.name.lower()]
    print(f"  'Polo T-shirt' items (not dresses): {len(polo)}, all topwear: {all(p.category == 'topwear' for p in polo)}")
    liners = [p for p in after if "liner" in p.name.lower()]
    print(f"  'Liner' items: {len(liners)}, all accessory: {all(p.category == 'accessory' for p in liners)}")
    shirts_in_bottoms = [
        p.name for p in after
        if p.category == "bottomwear" and SHIRT_FAMILY_RE.search(new.strip_brand(p.name, p.brand).lower())
    ]
    print(f"  shirt-family items in bottomwear: {len(shirts_in_bottoms)}")
    kids_in_adult = [p for p in after if p.gender == "kids" and "kids" not in GENDER_POOL.get("female", set())]
    adult_reach = sum(1 for p in after if p.gender == "kids" and p.gender in GENDER_POOL["female"] | GENDER_POOL["male"])
    print(f"  kids items reachable by adult requests: {adult_reach} (kids items total: {len(kids_in_adult)})")


if __name__ == "__main__":
    main()
