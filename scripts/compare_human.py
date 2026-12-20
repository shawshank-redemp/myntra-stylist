"""Compare friends' ratings (results/human_rating.csv) with the LLM judge's scores.

Agreement is reported two ways for each dimension:
  within 1 point  - |human - judge| <= 1   (the usual bar for a 1-5 scale)
  exact           - human == judge

Usage:
  python3.11 scripts/compare_human.py                  # latest run file
  python3.11 scripts/compare_human.py results/run_v1_....json
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUMAN_CSV = ROOT / "results" / "human_rating.csv"

# CSV column -> judge dimension
DIMENSIONS = {
    "occasion_score": "occasion_fit",
    "style_score": "style_match",
    "coherence_score": "coherence",
}


def latest_run() -> Path:
    runs = sorted((ROOT / "results").glob("run_*.json"))
    if not runs:
        raise SystemExit("No results/run_*.json found. Run evaluate.py first.")
    return runs[-1]


def read_ratings() -> list[dict]:
    with HUMAN_CSV.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rated = []
    for row in rows:
        try:
            scores = {col: int(row[col]) for col in DIMENSIONS}
        except (KeyError, ValueError):
            continue  # blank or invalid rows are skipped, not guessed
        if any(not 1 <= s <= 5 for s in scores.values()):
            continue
        rated.append({"request_id": row["request_id"], "scores": scores})
    return rated


def main() -> None:
    run_path = Path(sys.argv[1]) if len(sys.argv) > 1 else latest_run()
    run = json.loads(run_path.read_text(encoding="utf-8"))
    judge_by_id = {
        r["id"]: r["judge"]["scores"]
        for r in run["records"]
        if r.get("judge") and "scores" in r["judge"]
    }

    rated = [r for r in read_ratings() if r["request_id"] in judge_by_id]
    print(f"Run: {run_path.name}")
    print(f"Rated outfits matched to judge scores: {len(rated)}")
    if not rated:
        print("No filled ratings yet. Fill occasion_score, style_score and coherence_score (1-5) in results/human_rating.csv.")
        return

    print(f"\n{'dimension':<12} {'within 1 point':>16} {'exact':>10} {'mean |diff|':>13}")
    total_within = total_exact = total_n = 0
    for column, dimension in DIMENSIONS.items():
        diffs = [abs(r["scores"][column] - judge_by_id[r["request_id"]][dimension]) for r in rated]
        within = sum(1 for d in diffs if d <= 1)
        exact = sum(1 for d in diffs if d == 0)
        n = len(diffs)
        total_within += within
        total_exact += exact
        total_n += n
        print(f"{dimension:<12} {100 * within / n:>14.0f}% {100 * exact / n:>9.0f}% {sum(diffs) / n:>13.2f}")
    print(f"{'overall':<12} {100 * total_within / total_n:>14.0f}% {100 * total_exact / total_n:>9.0f}%")


if __name__ == "__main__":
    main()
