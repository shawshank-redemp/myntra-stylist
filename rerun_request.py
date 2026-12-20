"""Re-run one request on every version and patch it into the merged run files.

Usage:
  python3.11 rerun_request.py trv-04 --key-env GEMINI_API_KEY_5

Replaces that request's record in each results/run_<version>_*_merged.json,
recomputes the summary, and writes the file back under the same name.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402

import evaluate  # noqa: E402
from catalog import load_catalog  # noqa: E402

TESTS = ROOT / "tests" / "requests.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("request_id")
    parser.add_argument("--key-env", required=True)
    parser.add_argument("--versions", nargs="+", default=list(evaluate.VERSIONS))
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    key = os.getenv(args.key_env)
    if not key:
        raise SystemExit(f"{args.key_env} is empty or missing in .env")
    os.environ["GEMINI_API_KEY"] = key

    req = next(r for r in json.loads(TESTS.read_text(encoding="utf-8")) if r["id"] == args.request_id)
    products, _ = load_catalog()

    for version in args.versions:
        path = max((ROOT / "results").glob(f"run_{version}_*_merged.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        print(f"[{version}] re-running {req['id']} ...", flush=True)
        record = evaluate.evaluate_request(req, products, version)
        print(f"  -> {record['status']}", flush=True)
        data.setdefault("replaced", []).append({"id": req["id"], "previous": next(r for r in data["records"] if r["id"] == req["id"])})
        data["records"] = [record if r["id"] == req["id"] else r for r in data["records"]]
        data["summary"] = evaluate.summarise(data["records"])
        data.setdefault("patched", []).append({"id": req["id"], "key": args.key_env})
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  patched {path.name}", flush=True)


if __name__ == "__main__":
    main()
