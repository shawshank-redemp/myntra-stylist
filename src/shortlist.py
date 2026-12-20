"""Phase 2, step 1 (code only): filter by gender and budget, then shortlist per
category by TF-IDF similarity between the request text and the product name.

Pure Python, no sklearn, so this step runs and is testable without any API key.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from catalog import CATEGORIES, Product

SHORTLIST_SIZE = 30

STOPWORDS = frozenset(
    "a an and are as at be but by for from in into is it of on or so the to with "
    "i me my we our you your want need like something outfit wear dress look "
    "for a".split()
)

# Requested gender -> product genders that may be shown for it.
# Kids items only ever reach boy/girl requests, never adults.
GENDER_POOL = {
    "female": {"female", "unisex"},
    "male": {"male", "unisex"},
    "girl": {"girl", "kids"},
    "boy": {"boy", "kids"},
}


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", text.lower()) if t not in STOPWORDS]


def filter_pool(products: list[Product], gender: str, budget_inr: float) -> list[Product]:
    """Products the requested gender may wear, each priced within budget."""
    if gender not in GENDER_POOL:
        raise ValueError(f"gender must be one of {sorted(GENDER_POOL)}, got {gender!r}")
    allowed = GENDER_POOL[gender]
    return [p for p in products if p.gender in allowed and p.price <= budget_inr]


def tfidf_rank(query: str, pool: list[Product]) -> list[tuple[float, Product]]:
    """Score each product's name against the query with TF-IDF cosine similarity.

    IDF is computed over `pool` (the products being ranked), so words common in
    the category carry little weight.
    """
    docs = [tokenize(p.name) for p in pool]
    n_docs = len(docs)
    df: Counter[str] = Counter()
    for doc in docs:
        df.update(set(doc))
    idf = {term: math.log((1 + n_docs) / (1 + count)) + 1.0 for term, count in df.items()}

    query_tf = Counter(tokenize(query))
    query_vec = {t: tf * idf[t] for t, tf in query_tf.items() if t in idf}
    query_norm = math.sqrt(sum(v * v for v in query_vec.values()))

    scored: list[tuple[float, Product]] = []
    for doc, product in zip(docs, pool):
        if not query_norm or not doc:
            scored.append((0.0, product))
            continue
        doc_tf = Counter(doc)
        doc_vec = {t: tf * idf[t] for t, tf in doc_tf.items()}
        dot = sum(query_vec[t] * doc_vec[t] for t in query_vec if t in doc_vec)
        doc_norm = math.sqrt(sum(v * v for v in doc_vec.values()))
        score = dot / (query_norm * doc_norm) if doc_norm else 0.0
        scored.append((score, product))
    return scored


def shortlist(
    request: str,
    gender: str,
    budget_inr: float,
    products: list[Product],
    size: int = SHORTLIST_SIZE,
) -> dict[str, list[Product]]:
    """Return up to `size` candidates per category, best TF-IDF match first.

    Ties (including the all-zero case where the request shares no words with
    any name) break toward the cheaper item, so the shortlist stays affordable.
    """
    pool = filter_pool(products, gender, budget_inr)
    result: dict[str, list[Product]] = {}
    for category in CATEGORIES:
        candidates = [p for p in pool if p.category == category]
        ranked = sorted(tfidf_rank(request, candidates), key=lambda sp: (-sp[0], sp[1].price))
        result[category] = [p for _, p in ranked[:size]]
    return result
