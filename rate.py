"""Friend rating page. One outfit at a time; scores go to results/human_rating.csv.

Run:  streamlit run rate.py

Friends see the request and the outfit only. Judge scores are never shown here
and are not in the CSV, so the ratings stay independent.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "results" / "human_rating.csv"
SCORE_COLUMNS = ["occasion_score", "style_score", "coherence_score"]

QUESTIONS = {
    "occasion_score": "How well does this outfit suit the occasion?",
    "style_score": "How well does it match the style asked for?",
    "coherence_score": "Do the pieces go together (formality, colours)?",
}


def read_rows() -> tuple[list[str], list[dict]]:
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def write_rows(fieldnames: list[str], rows: list[dict]) -> None:
    """Write to a temp file, then swap it in, so a crash cannot corrupt the sheet."""
    tmp = CSV_PATH.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, CSV_PATH)


def is_rated(row: dict) -> bool:
    return all(row.get(col, "").strip() for col in SCORE_COLUMNS)


def main() -> None:
    st.set_page_config(page_title="Rate outfits", page_icon="⭐", layout="centered")
    st.title("Rate an outfit")

    if not CSV_PATH.exists():
        st.error(f"Rating sheet not found: {CSV_PATH}")
        st.stop()

    fieldnames, rows = read_rows()
    rated_count = sum(1 for r in rows if is_rated(r))
    st.progress(rated_count / len(rows) if rows else 1.0, text=f"{rated_count} of {len(rows)} rated")

    remaining = [i for i, r in enumerate(rows) if not is_rated(r)]
    if not remaining:
        st.success("All outfits are rated. Thank you!")
        st.stop()

    # Start at the first unrated outfit; keep the friend on the same one across reruns.
    if "current_id" not in st.session_state or st.session_state.current_id not in {r["request_id"] for r in rows}:
        st.session_state.current_id = rows[remaining[0]]["request_id"]
    current = next(r for r in rows if r["request_id"] == st.session_state.current_id)

    st.subheader("Request")
    st.write(f"“{current['request']}”")
    st.caption(f"Gender: {current['gender']} · Budget: ₹{float(current['budget_inr']):,.0f}")

    st.subheader("Outfit")
    for piece in current["outfit"].split(" ; "):
        st.markdown(f"- {piece}")

    st.divider()
    answers: dict[str, int | None] = {}
    for col, question in QUESTIONS.items():
        answers[col] = st.radio(
            question,
            options=[1, 2, 3, 4, 5],
            index=None,
            horizontal=True,
            key=f"{current['request_id']}_{col}",
            help="1 = very poor, 5 = excellent",
        )

    col_save, col_skip = st.columns(2)
    if col_save.button("Save and next", type="primary", use_container_width=True):
        if any(v is None for v in answers.values()):
            st.warning("Please rate all three questions before saving.")
        else:
            for row in rows:
                if row["request_id"] == current["request_id"]:
                    for col, value in answers.items():
                        row[col] = str(value)
            write_rows(fieldnames, rows)
            nxt = [i for i, r in enumerate(rows) if not is_rated(r)]
            st.session_state.current_id = rows[nxt[0]]["request_id"] if nxt else current["request_id"]
            st.rerun()

    if col_skip.button("Skip for now", use_container_width=True):
        later = [r for r in rows if not is_rated(r) and r["request_id"] != current["request_id"]]
        if later:
            st.session_state.current_id = later[0]["request_id"]
            st.rerun()
        st.info("No other outfits left to rate. Save this one or come back later.")


if __name__ == "__main__":
    main()
