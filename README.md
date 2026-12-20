# Occasion Stylist

**Tell it the occasion and your budget. Get one complete outfit that fits both.**

An AI stylist that builds a full look from a real fashion catalog (10,696 Myntra products), plus the evaluation I used to decide which version to ship.

![How the stylist works]
```mermaid
flowchart LR
    A["Shopper: occasion + budget + gender"] --> B["Filter catalog<br/>gender, price"]
    B --> C["Shortlist ~30 items<br/>per category"]
    C --> D["Formality planner<br/>(V2)"]
    D --> E["LLM picks one look"]
    E --> F{"Code checks<br/>budget, complete,<br/>items exist, gender"}
    F -- pass --> G["Outfit card +<br/>View on Myntra links"]
    F -- incomplete --> H["Rerun on V1.5"] --> G
```

### TL;DR

- **The highest-scoring version broke the shopper's budget on 18% of outfits.** Quality scores alone would have shipped the wrong thing.
- **Moving the budget rule from the prompt into code fixed it completely** (9 of 50 over budget → 0), for a 0.1-point drop in judge score.
- **Shipped V2:** budget-safe, the best outfit coherence, 9% fewer tokens. **20 real people rated its outfits**, and their scores matched the AI judge within one point 77% of the time.

---

## The problem

**Who:** someone dressing for a specific occasion (a wedding, a festival, an interview) on a fixed budget.

**What goes wrong today:** shopping apps are built to find *items*, not *outfits*. The shopper has to:
1. search each category separately (top, bottom, shoes, accessory),
2. work out in their head whether the pieces go together and suit the occasion,
3. add up the prices, and often find out they're over budget only at the cart.

**The promise:** describe the occasion, set a budget, and get **one** complete look that suits the occasion and is **guaranteed** to fit the budget, with a link to each piece.

## What I built

```mermaid
flowchart LR
    A["Shopper: occasion + budget + gender"] --> B["Filter catalog<br/>gender, price"]
    B --> C["Shortlist ~30 items<br/>per category"]
    C --> D["Formality planner<br/>(V2)"]
    D --> E["LLM picks one look"]
    E --> F{"Code checks<br/>budget, complete,<br/>items exist, gender"}
    F -- pass --> G["Outfit card +<br/>View on Myntra links"]
    F -- incomplete --> H["Rerun on V1.5"] --> G
```

A complete look is a top and bottom, or a one-piece. Footwear and an accessory are added only when a good match exists.

## How I measured a "good outfit"

Outfit quality has two very different parts, so I measured them differently:

| Kind of rule | Examples | How it's checked | Why |
|---|---|---|---|
| **Hard rules** (must never fail) | Within budget, complete outfit, items exist, right gender | **Code** (pass/fail) | A shopper won't forgive a broken budget. These can't be left to the model's judgement. |
| **Taste** (better or worse) | Occasion fit, style match, coherence | **LLM judge**, 1–5 | No code can say whether a kurta suits a sangeet. A judge can, roughly. |
| **Does the judge's taste match people's?** | Same three dimensions | **20 human raters** | An AI judge is only useful if it agrees with real shoppers. |

To avoid relying on one judge, a second judge from a different model family (local `qwen2.5:7b`) scored the same outfits.

## What I found

Three versions, the same 50 test requests:

| Version | What changed | Judge score (Gemini / local) | Over budget | Coherence (Gemini / local) | Tokens per request |
|---|---|---|---|---|---|
| V1 | Baseline: budget in the prompt only | **3.99** / 3.61 | **9 of 50** ❌ | — | 6,021 |
| V1.5 | + budget enforced in code | 3.89 / 3.57 | 0 ✅ | 3.48 / 3.38 | 6,020 |
| **V2 (shipped)** | + formality planner, keyword shortlist | 3.92 / **3.77** | 0 ✅ | **3.56 / 3.60** | **5,464** |

**1. The model doesn't reliably respect a budget when you only ask it to.** V1 put 18% of outfits over budget, even with the budget in the prompt. If I'd looked only at quality scores, I would have shipped it.

**2. A code guardrail fixed the budget at almost no cost to quality.** V1.5 checks the total in code. Over-budget outfits fell from 9 to 0, and the judge score dropped by just 0.10 (Gemini) and 0.04 (local).

**3. Planning formality first made outfits hang together better, and cheaper.** V2 decides how formal the look should be before picking items. Coherence rose under both judges, and token use fell 9%.

**4. The two judges disagree on the top spot, so I didn't trust the overall score.** Gemini ranks V1 > V2 > V1.5; the local judge ranks V2 > V1 > V1.5. All the gaps are 0.03 to 0.20 points. What both judges *do* agree on: V2 beats V1.5, and V2 has the best coherence.

**5. Real people largely agree with the judge.** 20 people (friends) rated V2 outfits using the rating kit. Their scores were within one point of the Gemini judge 77% of the time. The judge is a usable stand-in for quick iteration, but not a replacement for people.

## Decision: ship V2, with a V1.5 fallback

The app runs this path (`src/ship.py`). If a V2 outfit comes back incomplete, the request reruns on V1.5, and the outfit is labelled with the version that served it.

- **Why not V1:** it breaks the core promise. A stylist that goes over budget 18% of the time fails the shopper, whatever its taste score.
- **Why V2 over V1.5:** the same budget guarantee, better coherence under both judges, and 9% cheaper to run.
- **Why the fallback:** V2 returned 49 of 50 complete outfits. The fallback gets that to 50 of 50, and so far it has fired on 1 request in 50.

**What would change this decision:**
- If the fallback starts firing often, V2's token saving disappears, and plain V1.5 becomes the simpler choice.
- If more human ratings show people prefer V1.5's looks, coherence scores from the judges aren't telling the full story.

## If this went live: what I'd measure

| Metric | Type | Current value |
|---|---|---|
| **Add-to-cart from a look** (via "View on Myntra") | North star: did the look make someone want to buy? | Not live yet |
| Outfits within budget | Guardrail: never below 100% | 100% (V2, test set) |
| Complete outfits | Guardrail | 100% with fallback |
| 👍 rate on outfit cards | Quality signal from real users | Logging built (`logs/feedback.jsonl`) |
| Redo rate (same occasion asked again) | Dissatisfaction signal | Not live yet |
| Tokens per outfit | Cost | 5,464 (V2) |

## Bringing it to TV

![TV concept wireframe](docs/screenshots/tv_wireframe.png)

*A concept sketch, not a built screen. The look shown is a real outfit from the test run.*

Glance is building AI shopping for US viewers on a TV. The same stylist would need four changes:

| | Phone (this project) | TV |
|---|---|---|
| **Input** | Type the occasion | A remote is a poor keyboard: use voice, or take the occasion from what's on screen ("get the look from this scene") |
| **Output** | A full outfit card | Lean-back viewing: one or two looks, big images, a few buttons |
| **Catalog** | Myntra (India) | US retailers |
| **Checkout** | Link to the product page | Buy on TV, or **send the look to your phone** |

**The biggest open question:** do people want to shop *while* they watch? I'd test "send the look to my phone" first. It's the lowest-friction step, and it doesn't interrupt the show.

## What I'd do next

Ranked by impact on the shopper:

1. **Fix coherence.** It's the weakest dimension under both judges for every version. Test a code check that rejects clashing colours or mixed formality before an outfit is shown, then rerun the same 50 requests.
2. **Use more of the budget.** Looks often come in far under budget (₹1,326 and ₹3,683 on ₹5,000 requests). A shopper who sets ₹5,000 may expect more than ₹1,326 of outfit. Test aiming for 70–100% of the budget.
3. **Add product images.** People judge outfits by eye, and the cards are text-only today. The catalog has no image links, so this needs an image source.

Later: a "swap this item" button, then personalisation from past 👍/👎.

## Limitations

- **Directional ranking.** Judge gaps are 0.03 to 0.20 points on 50 outfits, and the two judges disagree on the top spot.
- **Small, friendly human sample.** 20 raters, mostly friends, rating V2 only. Enough to check the judge, not to compare versions.
- **One stylist model.** All outfits come from `gemini-3.1-flash-lite`. The second judge reduces, but doesn't remove, the chance that Gemini's judge favours Gemini's style.
- **2021 catalog.** Prices come from a 2021 scrape and may not match today's Myntra prices.
- **No images.** See "What I'd do next".

---

<details>
<summary><b>Under the hood: data, setup, evaluation, code layout</b></summary>

### Data

- **Source:** `data/catalog.csv`, a Myntra product export of 12,491 rows, scraped around 2021.
- **Cleaning:** 751 non-fashion items removed. Rows with an unknown gender, a missing price or no category match are dropped, leaving **10,696 products**.
- **Categories:** derived from the product name, then the description, with word-boundary matching. Kids' items only reach boy and girl requests. `scripts/audit_categories.py` prints before/after counts.

### Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in ONE API key
```

Set one of `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env`. The first one found is used, in that order. `MODEL` overrides the default model. Calls are throttled to about 9 per minute (`THROTTLE_SECONDS`) for free-tier limits.

### Run

```bash
streamlit run app.py                                  # web app, needs a key
python3.11 src/stylist.py "casual weekend minimal"    # one outfit from the command line
```

### Evaluate

```bash
python3.11 evaluate.py                # all 50 requests in tests/requests.json
python3.11 evaluate.py --limit 2      # quick smoke test
python3.11 scripts/three_way_judges.py                 # compare both judges across versions
python3.11 scripts/compare_human.py <merged_run.json>  # human vs judge agreement
```

Each outfit gets code checks (items exist, within budget, complete, gender matches) and a judge score (occasion fit, style match, coherence; also flags western/ethnic mixing and colour clashes). Failures are tagged `over_budget`, `catalog_gap` (no complete outfit possible from the catalog) or `model_error`.

### Code layout

| Path | What it does |
|---|---|
| `src/catalog.py` | Load and clean the catalog, derive categories |
| `src/shortlist.py` | Gender and budget filter, then ~30 items per category |
| `src/planner.py` | V2 formality planner |
| `src/stylist.py`, `src/stylist_v2.py` | V1, V1.5 and V2 stylists |
| `src/ship.py` | Shipped path: V2 with V1.5 fallback |
| `src/judge.py` | LLM judge prompt and scoring |
| `src/llm.py` | LLM calls at temperature 0, with token and latency logs |
| `evaluate.py` | Runs requests, code checks, judge, summary |
| `rating_kit/` | Human rating page, instructions, 20-outfit V2 sheet |
| `tests/requests.json` | 50 test requests (5 marked hard) |
| `results/` | Run files and human ratings |
| `app.py` | Streamlit app with 👍/👎 feedback |

</details>