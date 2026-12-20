"""Three-version table with both judges side by side, and whether the ranking holds.

Reads the latest merged run per version and the latest local-judge file whose
source_run matches that run. Prints per-version averages from each judge, the
within-1-point agreement, and the order of versions under each judge.
"""
from __future__ import annotations

import glob
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIMS = ("occasion_fit", "style_match", "coherence")
VERSIONS = [("v1", "V1"), ("v15", "V1.5"), ("v2", "V2")]


def latest(pattern: str) -> Path:
    return Path(sorted(glob.glob(str(ROOT / "results" / pattern)))[-1])


def local_for(run_name: str) -> dict:
    files = sorted(glob.glob(str(ROOT / "results" / "judge_ollama_*.json")))
    for f in reversed(files):
        data = json.loads(Path(f).read_text(encoding="utf-8"))
        if data["source_run"] == run_name:
            return data
    raise SystemExit(f"no local-judge file for {run_name}")


def main() -> None:
    results = {}
    for version, label in VERSIONS:
        run_path = latest(f"run_{version}_*_merged.json")
        run = json.loads(run_path.read_text(encoding="utf-8"))
        local = local_for(run_path.name)
        judged = {r["id"]: r["judge"]["scores"] for r in run["records"] if r.get("judge") and "scores" in r["judge"]}
        both = [row for row in local["rows"] if row["ollama"] and row["id"] in judged]
        stats = {}
        for d in DIMS:
            g = [judged[x["id"]][d] for x in both]
            o = [x["ollama"][d] for x in both]
            stats[d] = {
                "gemini": sum(g) / len(g),
                "ollama": sum(o) / len(o),
                "within1": sum(abs(a - b) <= 1 for a, b in zip(g, o)) / len(g),
                "n": len(g),
            }
        results[label] = stats

    print(f"{'dimension':<14}" + "".join(f"{l+' Gemini':>12}{l+' Ollama':>12}{'agree':>8}" for _, l in VERSIONS))
    for d in DIMS:
        row = f"{d:<14}"
        for _, l in VERSIONS:
            s = results[l][d]
            row += f"{s['gemini']:>12.2f}{s['ollama']:>12.2f}{s['within1']:>7.0%} "
        print(row)

    print("\nOverall mean of the three dimensions, and ranking (best first):")
    for judge in ("gemini", "ollama"):
        means = {l: sum(results[l][d][judge] for d in DIMS) / len(DIMS) for _, l in VERSIONS}
        order = sorted(means, key=means.get, reverse=True)
        print(f"  {judge:<7} " + "  ".join(f"{l} {means[l]:.2f}" for l in order) + f"   -> {' > '.join(order)}")
    print("\nN judged per version:", {l: results[l]['occasion_fit']['n'] for _, l in VERSIONS})


if __name__ == "__main__":
    main()
