# Stylist Eval

An AI outfit stylist for Myntra products, plus an evaluator that measures its picks.

## Data

- **Source:** `data/catalog.csv`, a Myntra product export of 12,491 rows.
- **Data year:** scraped around 2021. Prices are old and may not match today's Myntra prices.
- **After Phase 1:** 10,696 products kept. Rows are dropped for an unknown gender, a missing price, or no category match.
- **Footwear:** 1,371 products, above the 200 threshold, so there is no footwear limitation to note.
- **Outfits:** a complete outfit is top + bottom, or one one-piece. Footwear and accessories are optional and are suggested only when a good match exists.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in ONE API key
```

Set one of `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env`. The first one found is used, in that order. `MODEL` overrides the default model. Calls are throttled to about 9 per minute (`THROTTLE_SECONDS`) for free-tier limits.

## Evaluate

```bash
python3.11 evaluate.py                # all 50 requests in tests/requests.json
python3.11 evaluate.py --limit 2      # quick smoke test
python3.11 scripts/compare_human.py   # agreement with friends' ratings, after filling results/human_rating.csv
```

Each outfit gets code checks (IDs exist, within budget, complete, gender matches) and an LLM judge score (occasion fit, style match, coherence, plus western/ethnic mixing and colour clashes). Failures are tagged `catalog_gap` (no complete outfit possible from the catalog) or `model_error` (the model's output failed a check).

**Known limits:**
- The judge uses the same model family as the stylist, so it may favour its own style of answer.
- The catalog is a 2021 scrape with stale prices.
- TF-IDF matches product names, so occasion words such as "wedding" rarely help the shortlist.

## Run

```bash
python3.11 scripts/phase1_report.py    # catalog counts
python3.11 src/stylist.py "casual weekend minimal"   # one outfit, needs a key
streamlit run app.py                    # web page, needs a key
```

## Layout

- `src/catalog.py`: load and normalise the catalog, derive category from the product name.
- `src/shortlist.py`: gender and budget filter, then a TF-IDF shortlist of about 30 per category.
- `src/llm.py`: LLM call at temperature 0, with latency and token logging to `logs/llm_calls.jsonl`.
- `src/stylist.py`: Stylist V1, which ties the steps together.
- `src/judge.py`: LLM judge prompt and scoring.
- `evaluate.py`: runs all requests, code checks, judge, summary and worst-10 list.
- `scripts/compare_human.py`: agreement between friends' ratings and the judge.
- `tests/requests.json`: 50 test requests (5 marked `hard`).
- `results/`: run files, `human_rating.csv`, and the full run log.
- `app.py`: Streamlit page.

## Limitations

- **No human raters.** Outfits are scored by two LLM judges, not by people. The Gemini judge is the main judge. A local Ollama model (`qwen2.5:7b`) is a second, cross-model judge, run on the same V1.5 outfits to check how far the scores agree. Neither judge has been checked against human taste.
- **Judge agreement is directional.** With 50 outfits, agreement within one point is a rough signal, not a statistical result.
- **Small free-tier quota.** Runs were split across several API keys, and some requests needed reruns. Results come from a single model, `gemini-3.1-flash-lite`.
- **2021 catalog with old prices.** See the data year note above.

## Judge check: does the ranking hold under both judges?

Each version's 50 outfits were scored by the Gemini judge and by a local Ollama judge (`qwen2.5:7b`), using the same judge prompt. Run `python3.11 scripts/three_way_judges.py` to reprint the table.

| Judge | Overall mean (occasion, style, coherence) | Order, best first |
|---|---|---|
| Gemini | V1 3.99, V2 3.92, V1.5 3.89 | V1 > V2 > V1.5 |
| Local (Ollama) | V2 3.77, V1 3.61, V1.5 3.57 | V2 > V1 > V1.5 |

**The ranking does not hold across the two judges.** The top spot changes, and all the gaps are about 0.1 to 0.2 points on 50 outfits, which is not a reliable difference. The local judge scores every version lower, and it agrees with the Gemini judge within one point on occasion fit and coherence, but only about 68–80% on style.

What does hold under both judges: V1.5 has the lowest judge scores. It is the version that fixes the budget problem, so its case for shipping rests on the budget guarantee (V1 puts 9 of 50 outfits over budget), not on higher judge scores.

## Final recommendation

**Ship V2 with a completeness fallback.** If a V2 outfit comes back incomplete, that request is rerun through the V1.5 path, and the record is marked `served_by: v15 fallback`.

Why V2 over V1.5:
- **Both judges rank V2 above V1.5.** Gemini: 3.92 vs 3.89. Local: 3.77 vs 3.57. The Gemini gap is within noise; the local gap is larger.
- **Better coherence under both judges.** Gemini: 3.56 vs 3.48. Local: 3.60 vs 3.38.
- **About 9% fewer tokens per request.** 5,464 vs 6,020 on average.
- **Same budget guarantee.** Both fix the over-budget problem that V1 has (9 of 50).

Why not V1: it scores highest under the Gemini judge, but it puts 9 of 50 outfits over budget, and the local judge ranks it second.

Limits of this result:
- The fallback is used on one request so far (off-03). Its V1.5 rerun is included in V2's token average and in its judge scores.
- Judge gaps between versions are 0.1 to 0.2 points on 50 outfits. Treat the ranking as directional.

**Next priority: coherence.** Coherence is the weakest dimension under both judges for every version, and it's where V2 gains most. The next step is to test changes aimed at it, such as a check that rejects clashing colours or mixed formality before the outfit is returned, and then rerun the same 50 requests.
