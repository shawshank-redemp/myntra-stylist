"""Second judge: score the V1.5 outfits with a local Ollama model, using the same
judge prompt and message as src/judge.py, then compare with the Gemini judge.

Usage:
  python3.11 scripts/judge_compare.py [ollama-model] [version]
  (defaults: qwen2.5:7b, v15)

Reads the latest results/run_<version>_*_merged.json, writes results/judge_ollama_<version>_<model>_<ts>.json,
and prints the averages and within-1-point agreement per dimension.
"""
from __future__ import annotations

import glob
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from judge import JUDGE_SYSTEM_PROMPT, _clamp_score, build_judge_message  # noqa: E402
from llm import parse_json_object  # noqa: E402

DIMS = ("occasion_fit", "style_match", "coherence")
OLLAMA_URL = "http://localhost:11434/api/chat"


def ask_ollama(model: str, user_message: str) -> dict:
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        reply = json.loads(resp.read().decode("utf-8"))
    return parse_json_object(reply["message"]["content"])


def main() -> None:
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5:7b"
    version = sys.argv[2] if len(sys.argv) > 2 else "v15"
    path = Path(max(glob.glob(str(ROOT / "results" / f"run_{version}_*_merged.json"))))
    data = json.loads(path.read_text(encoding="utf-8"))
    judged_records = [r for r in data["records"] if r.get("judge") and "scores" in r["judge"]]

    rows = []
    for r in judged_records:
        try:
            parsed = ask_ollama(model, build_judge_message(r["request"], r["gender"], r["budget_inr"], r["items"]))
            scores = {d: _clamp_score(parsed[d]["score"]) for d in DIMS}
            rows.append({"id": r["id"], "gemini": r["judge"]["scores"], "ollama": scores, "error": None})
        except Exception as err:
            rows.append({"id": r["id"], "gemini": r["judge"]["scores"], "ollama": None,
                         "error": f"{type(err).__name__}: {err}"[:200]})
        print(f"  {r['id']}: {'error' if rows[-1]['error'] else 'ok'}", flush=True)

    scored = [x for x in rows if x["ollama"]]
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ROOT / "results" / f"judge_ollama_{version}_{model.replace(':', '_')}_{timestamp}.json"
    out.write_text(json.dumps({"source_run": path.name, "ollama_model": model, "rows": rows},
                              indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n{version} | Ollama model: {model}   outfits scored by both judges: {len(scored)} of {len(rows)}")
    print(f"{'dimension':<14}{'Gemini avg':>12}{'Ollama avg':>12}{'within 1 pt':>14}{'exact':>8}")
    for d in DIMS:
        g = [x["gemini"][d] for x in scored]
        o = [x["ollama"][d] for x in scored]
        within = sum(abs(a - b) <= 1 for a, b in zip(g, o))
        exact = sum(a == b for a, b in zip(g, o))
        n = len(scored) or 1
        print(f"{d:<14}{sum(g)/n:>12.2f}{sum(o)/n:>12.2f}{within/n:>13.0%}{exact/n:>8.0%}")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
