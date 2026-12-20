"""Streamlit page: request + gender + budget -> outfit cards and total vs budget.

Run:  streamlit run app.py
"""
from __future__ import annotations

import glob
import html
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

# catalog.py and stylist.py live in src/; Streamlit only adds this folder to sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

# On Streamlit Community Cloud, keys live in st.secrets, not in a .env file.
# Copy them into the environment so src/llm.py finds them the same way it does locally.
for _key in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "MODEL"):
    try:
        if _key in st.secrets and not os.environ.get(_key):
            os.environ[_key] = str(st.secrets[_key])
    except Exception:  # no secrets file locally: fall back to .env
        pass

from catalog import load_catalog  # noqa: E402
from ship import build_app_outfit  # noqa: E402


st.set_page_config(page_title="Stylist", page_icon="👗", layout="wide")

CSS = """
<style>
:root {
  --ink: #f5f3ff; --muted: #a9a3bd; --brand: #ff3f6c; --brand-2: #b89cff;
  --soft: #2a2440; --line: rgba(255, 255, 255, 0.09); --panel: #1d1930;
  --ok: #34d399; --warn: #f87171;
}
.block-container {max-width: 1180px; padding-top: 2rem;}

/* hero */
.hero {
  background: linear-gradient(135deg, #7c3aed 0%, #ff3f6c 100%);
  border-radius: 20px; padding: 2rem 2.25rem; color: #fff; margin-bottom: 1.25rem;
  box-shadow: 0 12px 30px rgba(124, 58, 237, 0.25);
}
.hero {position: relative; overflow: hidden;}
.hero::after {
  content: ""; position: absolute; right: -80px; top: -80px; width: 320px; height: 320px;
  background: radial-gradient(circle, rgba(255,255,255,0.28), transparent 70%); border-radius: 50%;
}
.eyebrow {text-transform: uppercase; letter-spacing: 0.18em; font-size: 0.75rem; font-weight: 700; opacity: 0.85; margin-bottom: 0.6rem;}
.hero h1 {
  font-family: Georgia, "Times New Roman", serif; font-size: 3.2rem; line-height: 1.05;
  margin: 0 0 0.75rem 0; font-weight: 700; letter-spacing: -0.01em;
}
.hero p {margin: 0; opacity: 0.95; font-size: 1.1rem; max-width: 640px;}
.pills {display: flex; gap: 0.6rem; flex-wrap: wrap; margin-top: 1.4rem;}
.pill {background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.3); border-radius: 999px; padding: 0.35rem 0.85rem; font-size: 0.85rem; font-weight: 600;}

/* how it works */
.steps {display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin: 1.25rem 0 0.5rem 0;}
.step {background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 1rem 1.1rem;}
.step-num {font-family: Georgia, serif; font-size: 1.6rem; color: var(--brand); font-weight: 700;}
.step-title {font-weight: 700; color: var(--ink); margin: 0.2rem 0;}
.step-body {color: var(--muted); font-size: 0.88rem; line-height: 1.4;}

.example-head {font-family: Georgia, serif; font-size: 1.5rem; color: var(--ink); margin: 1.75rem 0 0.2rem 0;}
.example-sub {color: var(--muted); font-size: 0.9rem; margin-bottom: 0.9rem;}
@media (max-width: 800px) {.steps {grid-template-columns: 1fr;} .hero h1 {font-size: 2.3rem;}}

/* request form */
div[data-testid="stForm"] {
  background: var(--panel); border: 1px solid var(--line); border-radius: 18px;
  padding: 1.25rem 1.5rem; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
}
div[data-testid="stForm"] button[kind="primaryFormSubmit"],
div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] button {
  background: linear-gradient(135deg, #7c3aed, #ff3f6c); color: #fff; border: none;
  border-radius: 10px; font-weight: 700; padding: 0.55rem 1.4rem; width: 100%;
}
div[data-testid="stForm"] div[data-testid="stFormSubmitButton"] button:hover {filter: brightness(1.08); color: #fff; border: none;}

/* budget bar */
.budget {
  background: var(--panel); border: 1px solid var(--line); border-radius: 16px;
  padding: 1rem 1.25rem; margin: 1.25rem 0; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
}
.budget-row {display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.5rem;}
.budget-total {font-size: 1.6rem; font-weight: 800; color: var(--ink);}
.budget-meta {color: var(--muted); font-size: 0.92rem;}
.bar {height: 10px; background: var(--soft); border-radius: 999px; overflow: hidden; margin-top: 0.75rem;}
.bar-fill {height: 100%; border-radius: 999px; background: linear-gradient(90deg, #7c3aed, #ff3f6c);}
.bar-fill.over {background: var(--warn);}
.badge {display: inline-block; border-radius: 999px; padding: 0.2rem 0.7rem; font-size: 0.8rem; font-weight: 700;}
.badge.ok {background: rgba(52, 211, 153, 0.15); color: var(--ok);}
.badge.over {background: rgba(248, 113, 113, 0.15); color: var(--warn);}

/* outfit cards */
.slot-grid {display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem;}
.card {
  background: var(--panel); border: 1px solid var(--line); border-radius: 18px; padding: 1.1rem 1.2rem;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25); display: flex; flex-direction: column; height: 100%;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}
.card:hover {transform: translateY(-3px); box-shadow: 0 12px 28px rgba(124, 58, 237, 0.25);}
.slot {
  align-self: flex-start; font-size: 0.72rem; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase;
  background: var(--soft); color: var(--brand-2); border-radius: 999px; padding: 0.25rem 0.65rem;
}
.name {font-size: 1.02rem; font-weight: 700; color: var(--ink); line-height: 1.3; margin: 0.7rem 0 0.2rem 0;}
.brand {color: var(--muted); font-size: 0.9rem; margin-bottom: 0.6rem;}
.meta {display: flex; gap: 0.4rem; flex-wrap: wrap; margin-bottom: 0.7rem;}
.chip {font-size: 0.78rem; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 0.15rem 0.55rem;}
.price {font-size: 1.5rem; font-weight: 800; color: var(--ink); margin-bottom: 0.6rem;}
.reason {
  background: var(--soft); border-left: 3px solid var(--brand-2); border-radius: 8px;
  padding: 0.6rem 0.75rem; color: #d9d3ea; font-size: 0.9rem; line-height: 1.45; margin-bottom: 0.9rem;
}
.cta {
  margin-top: auto; text-align: center; background: linear-gradient(135deg, #7c3aed, #ff3f6c);
  color: #fff !important; text-decoration: none; font-weight: 700; padding: 0.6rem 1rem; border-radius: 10px;
}
.cta:hover {filter: brightness(1.1); color: #fff !important;}
.share {margin: -0.4rem 0 0.9rem 0;}
.share-label {font-size: 0.75rem; color: var(--muted); margin-bottom: 0.3rem;}
.share-bar {height: 6px; background: var(--soft); border-radius: 999px; overflow: hidden;}
.share-fill {height: 100%; background: linear-gradient(90deg, #7c3aed, #ff3f6c);}
.topbar {display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
  padding: 0.6rem 0.2rem 1rem 0.2rem; border-bottom: 1px solid var(--line); margin-bottom: 1.25rem;}
.logo {font-family: Georgia, serif; font-size: 1.5rem; font-weight: 700; color: var(--ink);}
.logo span {color: var(--brand);}
.nav {display: flex; gap: 1.1rem; flex-wrap: wrap; color: var(--muted); font-size: 0.9rem; font-weight: 600;}
.section-head {font-family: Georgia, serif; font-size: 1.35rem; color: var(--ink); margin: 1.5rem 0 0.7rem 0;}
.look-head {font-family: Georgia, serif; font-size: 1.35rem; color: var(--ink); margin: 0.5rem 0 0.8rem 0;}

.empty {
  text-align: center; color: var(--muted); padding: 2.5rem 1rem; border: 2px dashed rgba(255, 255, 255, 0.14);
  border-radius: 18px; margin-top: 1.25rem;
}
.empty b {color: var(--ink); font-size: 1.05rem;}
.footer {color: var(--muted); font-size: 0.8rem; margin-top: 1.5rem; text-align: center;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_data
def _catalog():
    products, _ = load_catalog()
    return products


def share_html(price: float, total: float) -> str:
    """How much of the look this item takes up, as a small bar."""
    pct = (price / total * 100) if total else 0
    return (f'<div class="share"><div class="share-label">{pct:.0f}% of this look</div>'
            f'<div class="share-bar"><div class="share-fill" style="width:{pct:.0f}%"></div></div></div>')


def product_card_from_dict(item: dict, result: dict) -> str:
    """HTML for one outfit card. The link opens Myntra in a new tab."""
    url = f"https://www.myntra.com/{item['id']}"
    slot = html.escape(item["slot"].replace("_", " "))
    colour = html.escape(item["colour"] or "colour n/a")
    return f"""
<div class="card">
  <span class="slot">{slot}</span>
  <div class="name">{html.escape(item['name'])}</div>
  <div class="brand">{html.escape(item['brand'])}</div>
  <div class="meta"><span class="chip">{colour}</span><span class="chip">{html.escape(item['gender'])}</span></div>
  <div class="price">₹{item['price']:,.0f}</div>
  {share_html(item['price'], result['total'])}
  <div class="reason">{html.escape(item['reason'])}</div>
  <a class="cta" href="{url}" target="_blank" rel="noopener noreferrer">View on Myntra ↗</a>
</div>
"""


ROOT = Path(__file__).resolve().parent
EXAMPLE_ID = "wed-01"  # a saved V2 outfit from the 50-request test run


def example_html() -> str:
    """A saved outfit from the test run, shown as a static example. No model call."""
    files = sorted(glob.glob(str(ROOT / "results" / "run_v2_*_merged.json")))
    if not files:
        return ""
    data = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
    record = next((r for r in data["records"] if r["id"] == EXAMPLE_ID and r.get("items")), None)
    if not record:
        return ""
    cards = []
    for it in record["items"]:
        url = f"https://www.myntra.com/{it['id']}"
        cards.append(f"""
<div class="card">
  <span class="slot">{html.escape(it['slot'].replace('_', ' '))}</span>
  <div class="name">{html.escape(it['name'])}</div>
  <div class="brand">{html.escape(it['brand'])}</div>
  <div class="meta"><span class="chip">{html.escape(it['colour'] or 'colour n/a')}</span><span class="chip">{html.escape(record['gender'])}</span></div>
  <div class="price">₹{it['price']:,.0f}</div>
  {share_html(it['price'], sum(x['price'] for x in record['items']))}
  <div class="reason">{html.escape(it['reason'])}</div>
  <a class="cta" href="{url}" target="_blank" rel="noopener noreferrer">View on Myntra ↗</a>
</div>""")
    total = sum(it["price"] for it in record["items"])
    return (
        '<div class="example-head">An example look</div>'
        f'<div class="example-sub">“{html.escape(record["request"])}” · budget ₹{record["budget_inr"]:,.0f} · '
        f'outfit total ₹{total:,.0f} · from our test run</div>'
        f'<div class="slot-grid">{"".join(cards)}</div>'
    )


def budget_bar(total: float, budget: float) -> str:
    """Spend vs budget: a bar, the amount left or over, and a status badge."""
    used = min(total / budget, 1.0) if budget else 0.0
    over = total > budget
    left = budget - total
    fill_class = "bar-fill over" if over else "bar-fill"
    badge = (
        '<span class="badge over">Over budget</span>' if over
        else '<span class="badge ok">Within budget</span>'
    )
    status = f"₹{abs(left):,.0f} over" if over else f"₹{left:,.0f} left"
    return f"""
<div class="budget">
  <div class="budget-row">
    <div><div class="budget-meta">Outfit total</div><div class="budget-total">₹{total:,.0f}</div></div>
    <div style="text-align:right">{badge}<div class="budget-meta" style="margin-top:0.35rem">{status} of ₹{budget:,.0f}</div></div>
  </div>
  <div class="bar"><div class="{fill_class}" style="width:{used * 100:.0f}%"></div></div>
</div>
"""


st.markdown(
    """
<div class="topbar">
  <div class="logo">Stylist<span>.</span></div>
  <div class="nav"><span>Festive</span><span>Wedding</span><span>Party</span><span>Office</span><span>Beach</span></div>
</div>
<div class="hero">
  <div class="eyebrow">AI personal stylist · Myntra catalog</div>
  <h1>Dress for the occasion.<br>Stay within budget.</h1>
  <p>Tell us where you're going and what you can spend. We build a complete look: top, bottom or one-piece, footwear and an accessory.</p>
</div>
""",
    unsafe_allow_html=True,
)

OCCASIONS = {
    "Festive · ₹5,000": ("Diwali, festive, ethnic", 5000),
    "Wedding guest · ₹8,000": ("wedding guest, ethnic, elegant", 8000),
    "Party night · ₹4,000": ("party night, bold, western", 4000),
    "Office · ₹3,000": ("office, smart casual", 3000),
    "Beach day · ₹2,500": ("beach day, light, casual", 2500),
}

st.session_state.setdefault("occasion", "")
st.session_state.setdefault("budget", 5000)


def pick_occasion() -> None:
    """Fill the form with the chosen occasion's wording and suggested budget."""
    choice = st.session_state.get("occasion_pick")
    if choice in OCCASIONS:
        occasion, budget = OCCASIONS[choice]
        st.session_state["occasion"] = occasion
        st.session_state["budget"] = budget


st.markdown('<div class="section-head">Shop by occasion</div>', unsafe_allow_html=True)
st.pills("Shop by occasion", list(OCCASIONS), key="occasion_pick", on_change=pick_occasion,
         label_visibility="collapsed")

st.markdown('<div class="section-head">Or describe it yourself</div>', unsafe_allow_html=True)
with st.form("request"):
    request = st.text_input("Occasion and style", placeholder="e.g. Diwali, ethnic, bold", key="occasion")
    col1, col2 = st.columns(2)
    gender = col1.selectbox("Gender", ["female", "male", "girl", "boy"])
    budget = col2.number_input("Budget (INR)", min_value=500, max_value=100000, step=500, key="budget")
    submitted = st.form_submit_button("Build my outfit")

FEEDBACK_LOG = ROOT / "logs" / "feedback.jsonl"


def log_feedback(entry: dict) -> None:
    """Append one thumbs up/down to logs/feedback.jsonl. Used later as a human rating."""
    FEEDBACK_LOG.parent.mkdir(exist_ok=True)
    with FEEDBACK_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


if submitted:
    if not request.strip():
        st.warning("Enter an occasion or style first.")
    else:
        with st.spinner("Picking an outfit..."):
            try:
                outfit, served_by, plan = build_app_outfit(request, gender, float(budget), _catalog())
            except RuntimeError as err:
                st.error(str(err))
                st.stop()
        st.session_state["result"] = {
            "key": datetime.now().strftime("%Y%m%d%H%M%S%f"),
            "request": request, "gender": gender, "budget": float(budget),
            "served_by": served_by,
            "items": [{
                "slot": i.slot, "id": i.product.id, "name": i.product.name, "brand": i.product.brand,
                "colour": i.product.colour, "gender": i.product.gender, "price": i.product.price,
                "reason": i.reason,
            } for i in outfit.items],
            "total": outfit.total_inr,
            "unresolved": outfit.unresolved_ids,
            "llm": {
                "provider": outfit.llm.provider, "model": outfit.llm.model, "latency_s": outfit.llm.latency_s,
                "input_tokens": outfit.llm.input_tokens, "output_tokens": outfit.llm.output_tokens,
            } if outfit.llm else None,
            "voted": None,
        }

result = st.session_state.get("result")
if result:
    if not result["items"]:
        st.markdown(
            '<div class="empty"><b>No outfit fits this budget</b><br>Try a higher budget.</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(budget_bar(result["total"], result["budget"]), unsafe_allow_html=True)
        cards = "".join(
            product_card_from_dict(i, result) for i in result["items"]
        )
        st.markdown('<div class="look-head">Your look</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="slot-grid">{cards}</div>', unsafe_allow_html=True)

        vote = st.feedback("thumbs", key=f"fb_{result['key']}")
        if vote is not None and result["voted"] != vote:
            log_feedback({
                "ts": datetime.now().isoformat(timespec="seconds"),
                "vote": "up" if vote == 1 else "down",
                "request": result["request"], "gender": result["gender"], "budget_inr": result["budget"],
                "served_by": result["served_by"], "total_inr": result["total"],
                "items": [i["id"] for i in result["items"]],
            })
            result["voted"] = vote
            st.toast("Thanks, your feedback is saved.")

    if result["unresolved"]:
        st.warning(f"Model returned ids not in the shortlist: {result['unresolved']}")
    if result["llm"]:
        llm = result["llm"]
        st.markdown(
            f'<div class="footer">{result["served_by"]} · {html.escape(llm["provider"])} · {html.escape(llm["model"])} · '
            f'{llm["latency_s"]}s · {llm["input_tokens"]} in / {llm["output_tokens"]} out tokens</div>',
            unsafe_allow_html=True,
        )
else:
    st.markdown(
        """
<div class="steps">
  <div class="step"><div class="step-num">01</div><div class="step-title">Describe the moment</div>
    <div class="step-body">A wedding, a beach day, an interview. Add a style if you have one.</div></div>
  <div class="step"><div class="step-num">02</div><div class="step-title">Set your budget</div>
    <div class="step-body">We never go over it. Every outfit is checked against the real prices.</div></div>
  <div class="step"><div class="step-num">03</div><div class="step-title">Shop the look</div>
    <div class="step-body">Each piece links straight to Myntra, opening in a new tab.</div></div>
</div>
""",
        unsafe_allow_html=True,
    )
    example = example_html()
    if example:
        st.markdown(example, unsafe_allow_html=True)
