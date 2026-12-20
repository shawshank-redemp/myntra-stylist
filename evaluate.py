"""Phase 4 evaluator, for both stylist versions.

  --version v1   Stylist V1: raw request shortlist, no budget guardrail (stylist.py).
  --version v15  V1.5: V1 plus the code budget guardrail only.
  --version v2   V2: V1.5 plus the formality planner (keyword shortlist, formality hint).

Each request is run through the chosen stylist, checked in code, and scored by
the same LLM judge for both versions. Writes:
  results/run_<version>_<timestamp>.json   full record per request
  results/human_rating.csv                 20 outfits for friends to rate
                                           (written only if the file does not exist,
                                           so friends' ratings are never overwritten)
and prints a summary table plus the 10 worst outfits.

Usage:
  python3.11 evaluate.py --version v1
  python3.11 evaluate.py --version v2
  python3.11 evaluate.py --version v2 --limit 2    # smoke test
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

from catalog import load_catalog  # noqa: E402
from judge import judge_outfit  # noqa: E402
from llm import load_settings  # noqa: E402
from planner import plan_request  # noqa: E402
from shortlist import GENDER_POOL, shortlist  # noqa: E402
from stylist import build_outfit  # noqa: E402
from stylist_v2 import build_guarded_outfit, shortlist_v2  # noqa: E402

TESTS_PATH = ROOT / "tests" / "requests.json"
RESULTS_DIR = ROOT / "results"
HUMAN_CSV = RESULTS_DIR / "human_rating.csv"
HUMAN_SAMPLE_SIZE = 20
RANDOM_SEED = 42
VERSIONS = ("v1", "v15", "v2")

CODE_CHECKS = ("ids_exist", "within_budget", "complete", "gender_match")
JUDGE_DIMS = ("occasion_fit", "style_match", "coherence")


def code_checks(outfit, gender: str) -> dict[str, bool]:
    """Checks computed from the catalog, never from the model's own claims."""
    slots = {item.slot for item in outfit.items}
    allowed = GENDER_POOL[gender]
    return {
        "ids_exist": not outfit.unresolved_ids,
        "within_budget": outfit.total_inr <= outfit.budget_inr,
        "complete": ("top" in slots and "bottom" in slots) or ("one_piece" in slots),
        "gender_match": all(item.product.gender in allowed for item in outfit.items),
    }


def serialise_items(outfit) -> list[dict]:
    return [
        {
            "slot": item.slot,
            "id": item.product.id,
            "name": item.product.name,
            "brand": item.product.brand,
            "colour": item.product.colour,
            "price": item.product.price,
            "reason": item.reason,
        }
        for item in outfit.items
    ]


def call_record(llm) -> dict:
    return {
        "model": llm.model,
        "latency_s": llm.latency_s,
        "input_tokens": llm.input_tokens,
        "output_tokens": llm.output_tokens,
        "cost_usd": llm.estimated_cost_usd,
    }


def evaluate_request(req: dict, products: list, version: str) -> dict:
    """Evaluate one request. V2 falls back to the V1.5 path when its outfit is incomplete."""
    record = _evaluate_single(req, products, version)
    incomplete = record.get("failed_checks") and "complete" in record["failed_checks"]
    if version == "v2" and (incomplete or not record.get("items")):
        original = {k: record.get(k) for k in ("status", "error", "items", "checks", "failed_checks", "total_inr")}
        fallback = _evaluate_single(req, products, "v15")
        fallback["version"] = "v2"
        fallback["served_by"] = "v15 fallback (V2 outfit was incomplete)"
        fallback["v2_original"] = original
        return fallback
    record["served_by"] = "v2"
    return record


def _evaluate_single(req: dict, products: list, version: str) -> dict:
    record = {
        "id": req["id"],
        "request": req["request"],
        "gender": req["gender"],
        "budget_inr": req["budget_inr"],
        "occasion": req["occasion"],
        "style": req["style"],
        "hard": req.get("hard", False),
        "hard_type": req.get("hard_type"),
        "version": version,
        "status": None,
        "error": None,
        "items": [],
        "total_inr": 0,
        "checks": {},
        "failed_checks": [],
        "judge": None,
        "stylist_call": None,
        "judge_call": None,
        "planner_call": None,
        "plan": None,
        "guardrail_log": [],
        "model_total_inr": None,
    }

    # V2 planning happens first, because its keywords decide the shortlist.
    plan = None
    query = req["request"]
    if version == "v2":
        try:
            plan = plan_request(req["request"])
        except Exception as err:
            record["status"] = "model_error"
            record["error"] = f"planner: {type(err).__name__}: {err}"[:300]
            return record
        record["planner_call"] = call_record(plan.llm)
        record["plan"] = {"formality": plan.formality, "keywords": plan.keywords}
        query = plan.query

    # Catalog gap: no way to build a complete outfit within this gender and budget.
    if version == "v2":
        lists = shortlist_v2(query, req["gender"], req["budget_inr"], products)
    else:
        lists = shortlist(query, req["gender"], req["budget_inr"], products)
    has_separates = bool(lists["topwear"]) and bool(lists["bottomwear"])
    has_one_piece = bool(lists["one-piece"])
    if not (has_separates or has_one_piece):
        record["status"] = "catalog_gap"
        record["error"] = "no top+bottom or one-piece candidates within gender and budget"
        return record

    try:
        if version == "v1":
            outfit = build_outfit(req["request"], req["gender"], req["budget_inr"], products)
        else:
            outfit, extras = build_guarded_outfit(
                req["request"], req["gender"], req["budget_inr"], lists, plan=plan
            )
            record["guardrail_log"] = extras["guardrail_log"]
            record["model_total_inr"] = extras["model_total_inr"]
    except Exception as err:  # API, parse or validation failure
        record["status"] = "model_error"
        record["error"] = f"{type(err).__name__}: {err}"[:300]
        return record

    record["stylist_call"] = call_record(outfit.llm)
    record["items"] = serialise_items(outfit)
    record["total_inr"] = outfit.total_inr
    record["checks"] = code_checks(outfit, req["gender"])
    record["failed_checks"] = [name for name, ok in record["checks"].items() if not ok]

    if not record["items"]:
        record["status"] = "model_error"
        record["error"] = "model returned no items"
    elif record["failed_checks"] == ["within_budget"]:
        record["status"] = "over_budget"
        record["error"] = "failed code checks: within_budget"
    elif record["failed_checks"]:
        record["status"] = "model_error"
        record["error"] = "failed code checks: " + ", ".join(record["failed_checks"])
    else:
        record["status"] = "ok"

    # Judge every outfit that exists, including ones that failed code checks,
    # so the worst-10 list can show a score next to the failure.
    if record["items"]:
        try:
            judged = judge_outfit(req["request"], req["gender"], req["budget_inr"], record["items"])
            record["judge"] = {
                "scores": judged.scores,
                "reasons": judged.reasons,
                "mixes_western_ethnic": judged.mixes_western_ethnic,
                "colour_clash": judged.colour_clash,
                "pieces_go_together": judged.pieces_go_together,
                "pieces_note": judged.pieces_note,
                "mean": round(sum(judged.scores.values()) / len(judged.scores), 2),
            }
            record["judge_call"] = call_record(judged.llm)
        except Exception as err:
            record["judge"] = {"error": f"{type(err).__name__}: {err}"[:300]}
    return record


def summarise(records: list[dict]) -> dict:
    with_outfit = [r for r in records if r["items"]]
    judged = [r for r in records if r.get("judge") and "scores" in r["judge"]]
    calls = [c for r in records for c in (r["planner_call"], r["stylist_call"], r["judge_call"]) if c]
    planner_calls = [r["planner_call"] for r in records if r["planner_call"]]

    def rate(check: str) -> str:
        if not with_outfit:
            return "n/a"
        passed = sum(1 for r in with_outfit if r["checks"].get(check))
        return f"{passed}/{len(with_outfit)} ({100 * passed / len(with_outfit):.0f}%)"

    def avg(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 2) if values else None

    n = len(records)
    total_tokens = sum(c["input_tokens"] + c["output_tokens"] for c in calls)
    total_cost = sum(c["cost_usd"] or 0.0 for c in calls)
    together = [r["judge"]["pieces_go_together"] for r in judged]
    guardrail_actions = [a for r in records for a in r["guardrail_log"]]

    return {
        "requests": n,
        "status_counts": dict(Counter(r["status"] for r in records)),
        "error_tags": dict(Counter(r["error"].split(":")[0] if r["error"] else None for r in records if r["status"] != "ok")),
        "check_pass": {c: rate(c) for c in CODE_CHECKS},
        "judge_avg": {d: avg([r["judge"]["scores"][d] for r in judged]) for d in JUDGE_DIMS},
        "pieces_go_together": f"{sum(together)}/{len(together)}" if together else "n/a",
        "planner_latency_s": avg([c["latency_s"] for c in planner_calls]),
        "stylist_latency_s": avg([r["stylist_call"]["latency_s"] for r in records if r["stylist_call"]]),
        "judge_latency_s": avg([r["judge_call"]["latency_s"] for r in records if r["judge_call"]]),
        "tokens_per_request": round(total_tokens / n, 1) if n else None,
        "cost_per_request_usd": round(total_cost / n, 6) if n else None,
        "guardrail_swaps": sum(1 for a in guardrail_actions if a["action"] == "swap"),
        "guardrail_drops": sum(1 for a in guardrail_actions if a["action"] == "drop"),
    }


def worst_outfits(records: list[dict], count: int = 10) -> list[dict]:
    """Failed outfits first (they are worst by definition), then lowest judge mean."""
    def badness(r: dict) -> tuple:
        failed = r["status"] != "ok"
        mean = r["judge"]["mean"] if r.get("judge") and "mean" in r["judge"] else 0.0
        return (not failed, mean)  # sorts failures first, then low means

    candidates = [r for r in records if r["status"] != "ok" or (r.get("judge") and "mean" in r["judge"])]
    return sorted(candidates, key=badness)[:count]


def describe_failure(r: dict) -> str:
    parts = []
    if r["status"] != "ok":
        parts.append(f"{r['status']}: {r['error']}")
    if r.get("judge") and "scores" in r["judge"]:
        weakest = min(JUDGE_DIMS, key=lambda d: r["judge"]["scores"][d])
        parts.append(f"judge {weakest}={r['judge']['scores'][weakest]}: {r['judge']['reasons'][weakest]}")
        if r["judge"]["mixes_western_ethnic"]:
            parts.append("western/ethnic mix")
        if r["judge"]["colour_clash"]:
            parts.append("colour clash")
    return " | ".join(parts) or "no failure recorded"


def write_human_csv(records: list[dict]) -> int:
    """Create the rating sheet once. Never overwrite it, so friends' ratings survive."""
    if HUMAN_CSV.exists():
        with HUMAN_CSV.open(encoding="utf-8", newline="") as handle:
            rated = [r for r in csv.DictReader(handle) if r.get("occasion_score", "").strip()]
        if rated:
            return 0  # friends have started rating: never overwrite
    eligible = [r for r in records if r["items"]]
    rng = random.Random(RANDOM_SEED)
    sample = rng.sample(eligible, min(HUMAN_SAMPLE_SIZE, len(eligible)))
    RESULTS_DIR.mkdir(exist_ok=True)
    with HUMAN_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "request_id", "request", "gender", "budget_inr", "outfit",
            "occasion_score", "style_score", "coherence_score",
        ])
        for r in sample:
            outfit = " ; ".join(
                f"{i['slot']}: {i['name']} ({i['brand']}, {i['colour']}, Rs {i['price']:.0f})"
                for i in r["items"]
            )
            writer.writerow([r["id"], r["request"], r["gender"], r["budget_inr"], outfit, "", "", ""])
    return len(sample)


def print_summary(version: str, summary: dict, worst: list[dict]) -> None:
    print(f"\n=== Summary ({version}) ===")
    print(f"Requests: {summary['requests']}")
    print(f"Status: {summary['status_counts']}")
    print(f"Failure tags: {summary['error_tags']}")
    print("\nCode check pass rate (over outfits that were produced):")
    for name in CODE_CHECKS:
        print(f"  {name:<16} {summary['check_pass'][name]}")
    print(f"\nJudge average (1-5): {summary['judge_avg']}")
    print(f"Pieces go together (no western/ethnic mix, no clash): {summary['pieces_go_together']}")
    if version == "v2":
        print(f"Avg planner latency: {summary['planner_latency_s']} s")
        print(f"Guardrail: {summary['guardrail_swaps']} swaps, {summary['guardrail_drops']} drops")
    print(f"Avg stylist latency: {summary['stylist_latency_s']} s")
    print(f"Avg judge latency:   {summary['judge_latency_s']} s")
    print(f"Avg tokens per request (all calls): {summary['tokens_per_request']}")
    print(f"Est. cost per request: ${summary['cost_per_request_usd']}")

    print("\n=== 10 worst outfits ===")
    for r in worst:
        print(f"\n[{r['id']}] {r['request']}")
        print(f"  status: {r['status']}  mean judge: {r['judge']['mean'] if r.get('judge') and 'mean' in r['judge'] else 'n/a'}")
        print(f"  reason: {describe_failure(r)}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=VERSIONS, default="v1")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sample", type=int, default=None,
                        help="run a fixed random sample of N requests (same sample for every version)")
    parser.add_argument("--shard", default=None,
                        help="i/n: run requests i, i+n, ... (1-based i). Writes to results/shards/")
    parser.add_argument("--key-env", default=None,
                        help="name of the .env variable holding this shard's Gemini key, e.g. GEMINI_API_KEY_1")
    args = parser.parse_args()

    if args.key_env:
        load_dotenv(ROOT / ".env")
        key = os.getenv(args.key_env)
        if not key:
            raise SystemExit(f"{args.key_env} is empty or missing in .env")
        os.environ["GEMINI_API_KEY"] = key  # load_settings() picks this up

    settings = load_settings()  # fail fast if no key
    requests = json.loads(TESTS_PATH.read_text(encoding="utf-8"))
    if args.limit:
        requests = requests[: args.limit]
    if args.sample:
        chosen = set(random.Random(RANDOM_SEED).sample(range(len(requests)), args.sample))
        requests = [r for i, r in enumerate(requests) if i in chosen]
    shard_no = shard_count = None
    if args.shard:
        shard_no, shard_count = (int(x) for x in args.shard.split("/"))
        requests = requests[shard_no - 1 :: shard_count]

    products, _ = load_catalog()
    records: list[dict] = []
    started = time.time()
    for idx, req in enumerate(requests, 1):
        print(f"[{idx}/{len(requests)}] {req['id']}", flush=True)
        records.append(evaluate_request(req, products, args.version))
        print(f"  -> {records[-1]['status']}", flush=True)

    summary = summarise(records)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    RESULTS_DIR.mkdir(exist_ok=True)
    if shard_no is not None:
        run_path = RESULTS_DIR / "shards" / f"run_{args.version}_{timestamp}_shard{shard_no}of{shard_count}.json"
        run_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        run_path = RESULTS_DIR / f"run_{args.version}_{timestamp}.json"
    run_path.write_text(
        json.dumps(
            {
                "version": args.version,
                "timestamp": timestamp,
                "provider": settings["provider"],
                "model": settings["model"],
                "elapsed_s": round(time.time() - started, 1),
                "summary": summary,
                "shard": args.shard,
                "records": records,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = write_human_csv(records) if args.version == "v1" else 0  # sheet is made from V1

    print_summary(args.version, summary, worst_outfits(records))
    print(f"\nSaved: {run_path}")
    if rows:
        print(f"Saved: {HUMAN_CSV} ({rows} outfits to rate)")
    else:
        print("Human rating sheet left unchanged.")


if __name__ == "__main__":
    main()
