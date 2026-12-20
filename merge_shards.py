"""Merge the four shard runs of one version into a single results/run_<version>_<ts>_merged.json.

Usage:
  python3.11 merge_shards.py v1 v15 v2

For each version it takes the latest run for each shard number in results/shards/,
checks that all shards are present, puts the records back in the original request
order, and recomputes the summary with evaluate.summarise().
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from evaluate import summarise  # noqa: E402

SHARDS = ROOT / "results" / "shards"
TESTS = ROOT / "tests" / "requests.json"


def merge(version: str) -> Path:
    latest: dict[int, Path] = {}
    total = None
    for path in sorted(SHARDS.glob(f"run_{version}_*_shard*of*.json")):
        shard, count = path.stem.rsplit("_shard", 1)[1].split("of")
        latest[int(shard)] = path  # sorted by timestamp, so the last one wins
        total = int(count)
    if total is None or len(latest) != total:
        raise SystemExit(f"{version}: found shards {sorted(latest)} of {total}; need all of them")

    order = {r["id"]: i for i, r in enumerate(json.loads(TESTS.read_text(encoding="utf-8")))}
    records, meta = [], {}
    for path in latest.values():
        data = json.loads(path.read_text(encoding="utf-8"))
        records.extend(data["records"])
        meta = {"provider": data["provider"], "model": data["model"]}
    records.sort(key=lambda r: order[r["id"]])

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ROOT / "results" / f"run_{version}_{timestamp}_merged.json"
    out.write_text(json.dumps({
        "version": version, "timestamp": timestamp, **meta,
        "shards": [p.name for p in latest.values()],
        "summary": summarise(records), "records": records,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{version}: merged {len(records)} requests from {total} shards -> {out.name}")
    return out


if __name__ == "__main__":
    for v in sys.argv[1:] or ["v1", "v15", "v2"]:
        merge(v)
