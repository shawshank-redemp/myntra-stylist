"""Side-by-side comparison of two evaluator runs (V1 vs V2) on the same requests.

Prints:
  1. a metrics table: code checks, judge scores, pieces-go-together, latency, tokens, cost
  2. what happened to V1's 10 worst outfits (fixed / not fixed)
  3. new failures V2 introduced (failing in V2 but not in V1)

"Failing" means status != ok, or a judge mean below 3.0.
"Fixed" means V1 was failing and V2 is ok with a judge mean of at least 4.0.

Usage:
  python3.11 scripts/compare_versions.py                 # latest v1 and v2 runs
  python3.11 scripts/compare_versions.py --v1 results/run_v1_....json --v2 results/run_v2_....json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluate import CODE_CHECKS, JUDGE_DIMS, describe_failure, worst_outfits  # noqa: E402

FAIL_MEAN = 3.0
FIXED_MEAN = 4.0


def latest(version: str) -> Path:
    runs = sorted((ROOT / "results").glob(f"run_{version}_*.json"))
    if not runs:
        raise SystemExit(f"No results/run_{version}_*.json found. Run evaluate.py --version {version} first.")
    return runs[-1]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def mean_of(record: dict) -> float | None:
    judge = record.get("judge")
    return judge["mean"] if judge and "mean" in judge else None


def is_failing(record: dict) -> bool:
    mean = mean_of(record)
    return record["status"] != "ok" or (mean is not None and mean < FAIL_MEAN)


def fmt(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def print_table(s1: dict, s2: dict) -> None:
    rows: list[tuple[str, str, str]] = []
    rows.append(("status", str(s1["status_counts"]), str(s2["status_counts"])))
    for check in CODE_CHECKS:
        rows.append((f"check: {check}", s1["check_pass"][check], s2["check_pass"][check]))
    for dim in JUDGE_DIMS:
        rows.append((f"judge: {dim}", fmt(s1["judge_avg"][dim]), fmt(s2["judge_avg"][dim])))
    rows.append(("pieces go together", s1["pieces_go_together"], s2["pieces_go_together"]))
    rows.append(("planner latency (s)", fmt(s1.get("planner_latency_s")), fmt(s2.get("planner_latency_s"))))
    rows.append(("stylist latency (s)", fmt(s1["stylist_latency_s"]), fmt(s2["stylist_latency_s"])))
    rows.append(("judge latency (s)", fmt(s1["judge_latency_s"]), fmt(s2["judge_latency_s"])))
    rows.append(("tokens per request", fmt(s1["tokens_per_request"]), fmt(s2["tokens_per_request"])))
    rows.append(("cost per request ($)", fmt(s1["cost_per_request_usd"]), fmt(s2["cost_per_request_usd"])))
    rows.append(("guardrail swaps / drops", "n/a", f"{s2['guardrail_swaps']} / {s2['guardrail_drops']}"))

    width = max(len(r[0]) for r in rows)
    print(f"{'metric':<{width}}  {'V1':<34} {'V2':<34}")
    print("-" * (width + 72))
    for name, a, b in rows:
        print(f"{name:<{width}}  {a:<34} {b:<34}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--v1", type=Path, default=None)
    parser.add_argument("--v2", type=Path, default=None)
    args = parser.parse_args()

    p1 = args.v1 or latest("v1")
    p2 = args.v2 or latest("v2")
    run1, run2 = load(p1), load(p2)
    rec1 = {r["id"]: r for r in run1["records"]}
    rec2 = {r["id"]: r for r in run2["records"]}

    print(f"V1: {p1.name}")
    print(f"V2: {p2.name}\n")
    print_table(run1["summary"], run2["summary"])

    print("\n=== V1's 10 worst outfits: what V2 did ===")
    fixed, not_fixed = [], []
    for worst in worst_outfits(list(rec1.values())):
        v2 = rec2.get(worst["id"])
        if v2 is None:
            continue
        fixed_now = v2["status"] == "ok" and (mean_of(v2) or 0) >= FIXED_MEAN
        (fixed if fixed_now else not_fixed).append(worst["id"])
        print(f"\n[{worst['id']}] {worst['request']}")
        print(f"  V1: {worst['status']}, mean {fmt(mean_of(worst))}")
        print(f"  V2: {v2['status']}, mean {fmt(mean_of(v2))}  -> {'FIXED' if fixed_now else 'NOT FIXED'}")
        if not fixed_now:
            print(f"  V2 reason: {describe_failure(v2)}")
    print(f"\nFixed: {len(fixed)} of {len(fixed) + len(not_fixed)}  {fixed}")
    print(f"Not fixed: {len(not_fixed)}  {not_fixed}")

    print("\n=== New failures introduced by V2 (V1 was fine, V2 is failing) ===")
    new_failures = [
        rec2[rid] for rid in rec2
        if rid in rec1 and is_failing(rec2[rid]) and not is_failing(rec1[rid])
    ]
    if not new_failures:
        print("None.")
    for r in new_failures:
        v1 = rec1[r["id"]]
        print(f"\n[{r['id']}] {r['request']}")
        print(f"  V1: {v1['status']}, mean {fmt(mean_of(v1))}")
        print(f"  V2: {r['status']}, mean {fmt(mean_of(r))}")
        print(f"  V2 reason: {describe_failure(r)}")


if __name__ == "__main__":
    main()
