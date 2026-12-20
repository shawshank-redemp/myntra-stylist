"""Print Phase 1 results: load report, counts per category and per gender."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from catalog import CATEGORIES, load_catalog, counts  # noqa: E402


def main() -> None:
    products, report = load_catalog()
    by_category, by_gender = counts(products)

    print("Load report")
    print(f"  raw rows                    {report.raw_rows}")
    print(f"  dropped, no id             {report.dropped_no_id}")
    print(f"  dropped, no price          {report.dropped_no_price}")
    print(f"  dropped, unknown gender    {report.dropped_no_gender}")
    print(f"  dropped, no category match {report.uncategorised}")
    print(f"  kept                       {report.kept}")
    print()

    print("Products per category")
    for cat in CATEGORIES:
        print(f"  {cat:<12} {by_category.get(cat, 0):>5}")
    print(f"  {'total':<12} {sum(by_category.values()):>5}")
    print()

    print("Products per gender")
    for gender, n in by_gender.most_common():
        print(f"  {gender:<12} {n:>5}")


if __name__ == "__main__":
    main()
