"""Side-by-side table for V1, V1.5 and V2 on the same 50 requests.

Reads the latest results/run_v1_*.json, run_v15_*.json and run_v2_*.json.
Prints every code check, every judge score, pieces-go-together, latency,
tokens and cost per request, plus the guardrail counts.

Usage:
  python3.11 scripts/compare_three.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluate import CODE_CHECKS, JUDGE_DIMS  # noqa: E402

VERSIONS = [("v1", "V1"), ("v15", "V1.5"), ("v2", "V2")]


def latest(version: str) -> Path:
    runs = sorted((ROOT / "results").glob(f"run_{version}_*.json"))
    if not runs:
        raise SystemExit(f"No results/run_{version}_*.json found. Run evaluate.py --version {version} first.")
    return runs[-1]


def fmt(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.4f}" if value < 0.1 else f"{value:.2f}"
    return str(value)


def main() -> None:
    runs = {}
    for version, label in VERSIONS:
        path = latest(version)
        data = json.loads(path.read_text(encoding="utf-8"))
        runs[label] = (path, data["summary"])

    labels = [label for _, label in VERSIONS]
    rows: list[tuple[str, list[str]]] = []

    def add(name: str, getter) -> None:
        rows.append((name, [fmt(getter(runs[l][1])) for l in labels]))

    # Denominators: "of 50" = all requests; "of produced" = outfits that came back
    # (status ok or failed only a code check); "judge" = outfits the judge scored.
    add("requests run  [of 50]", lambda s: s["requests"])
    add("status ok  [of 50]", lambda s: s["status_counts"].get("ok", 0))
    add("status over_budget  [of 50]", lambda s: s["status_counts"].get("over_budget", 0))
    add("status model_error  [of 50]", lambda s: s["status_counts"].get("model_error", 0))
    for check in CODE_CHECKS:
        add(f"code: {check}  [of outfits produced]", lambda s, c=check: s["check_pass"][c])
    for dim in JUDGE_DIMS:
        add(f"judge: {dim}  [mean, judged outfits]", lambda s, d=dim: s["judge_avg"][d])
    add("pieces go together  [of judged outfits]", lambda s: s["pieces_go_together"])
    add("planner latency (s)  [mean]", lambda s: s.get("planner_latency_s"))
    add("stylist latency (s)  [mean]", lambda s: s.get("stylist_latency_s"))
    add("judge latency (s)  [mean]", lambda s: s.get("judge_latency_s"))
    add("tokens per request  [mean]", lambda s: s.get("tokens_per_request"))
    add("guardrail swaps  [total]", lambda s: s.get("guardrail_swaps", "n/a"))
    add("guardrail drops  [total]", lambda s: s.get("guardrail_drops", "n/a"))

    name_w = max(len(n) for n, _ in rows) + 2
    col_w = 30
    print("Runs:")
    for label in labels:
        print(f"  {label:<5} {runs[label][0].name}")
    print()
    print(f"{'metric':<{name_w}}" + "".join(f"{l:<{col_w}}" for l in labels))
    print("-" * (name_w + col_w * len(labels)))
    for name, values in rows:
        print(f"{name:<{name_w}}" + "".join(f"{v:<{col_w}}" for v in values))


if __name__ == "__main__":
    main()
