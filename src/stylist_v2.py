"""Stylist V2 = V1 + two changes:

1. Formality-aware search. A planner call turns the request into a formality
   level (1-5) and clothing keywords. The keywords drive the TF-IDF shortlist,
   and the formality level is passed to the stylist so footwear matches it.
2. Budget guardrail in code. After the model picks, the real total is computed
   from the catalog. If it is over budget, the most expensive item is swapped for
   the best-ranked cheaper shortlist item that fits what remains. Repeat until it
   fits. If no swap works, an optional item (footwear, accessory) is dropped.
   The model's own total is never used.

V1 (stylist.py) is untouched so the two can be compared.
"""
from __future__ import annotations

from catalog import CATEGORIES, Product
from llm import build_user_message, pick_outfit
from planner import Plan
from shortlist import SHORTLIST_SIZE, filter_pool, tfidf_rank
from stylist import Outfit, OutfitItem, _resolve

# Optional slots only offer items that actually match a keyword. Without this,
# zero-score items fill the list and the cheapest unrelated product wins the tie.
OPTIONAL_CATEGORIES = ("footwear", "accessory")


def shortlist_v2(
    query: str,
    gender: str,
    budget_inr: float,
    products: list[Product],
    size: int = SHORTLIST_SIZE,
) -> dict[str, list[Product]]:
    """Keyword shortlist for V2. Same as shortlist.shortlist() except that
    footwear and accessory keep only items with a non-zero keyword match."""
    pool = filter_pool(products, gender, budget_inr)
    result: dict[str, list[Product]] = {}
    for category in CATEGORIES:
        candidates = [p for p in pool if p.category == category]
        ranked = sorted(tfidf_rank(query, candidates), key=lambda sp: (-sp[0], sp[1].price))
        if category in OPTIONAL_CATEGORIES:
            ranked = [sp for sp in ranked if sp[0] > 0]
        result[category] = [p for _, p in ranked[:size]]
    return result

SLOT_CATEGORY = {
    "top": "topwear",
    "bottom": "bottomwear",
    "one_piece": "one-piece",
    "footwear": "footwear",
    "accessory": "accessory",
}
OPTIONAL_SLOTS = ("footwear", "accessory")
MAX_GUARDRAIL_STEPS = 10

FORMALITY_HINT = (
    "Occasion formality: {level}/5 (1 = very casual, 5 = very formal). "
    "Choose footwear that matches this level: formal shoes at 4-5, casual or none at 1-2."
)


def enforce_budget(items: list[OutfitItem], budget_inr: float, lists: dict[str, list[Product]]) -> tuple[list[OutfitItem], list[dict]]:
    """Bring the outfit under budget using catalog prices only.

    Returns the adjusted items and a log of every change made.
    """
    items = list(items)
    log: list[dict] = []

    def total() -> float:
        return sum(i.product.price for i in items)

    for _ in range(MAX_GUARDRAIL_STEPS):
        if total() <= budget_inr:
            break

        swapped = False
        # Most expensive item first. Only cheaper shortlist options are considered,
        # so every swap lowers the total.
        for item in sorted(items, key=lambda i: -i.product.price):
            remaining = budget_inr - (total() - item.product.price)
            cheaper = [
                p for p in lists[SLOT_CATEGORY[item.slot]]
                if p.price < item.product.price
            ]
            if not cheaper:
                continue
            # Shortlists are ranked best-first: prefer the best-ranked option that
            # fits the remaining budget; if none fits, take the cheapest so the
            # next pass has further to go.
            fitting = [p for p in cheaper if p.price <= remaining]
            new = fitting[0] if fitting else min(cheaper, key=lambda p: p.price)
            log.append({
                "action": "swap",
                "slot": item.slot,
                "fits_remaining": bool(fitting),
                "from": {"id": item.product.id, "name": item.product.name, "price": item.product.price},
                "to": {"id": new.id, "name": new.name, "price": new.price},
            })
            item.product = new
            item.reason = "Swapped for a cheaper option to keep the outfit within budget."
            swapped = True
            break

        if not swapped:
            optional = [i for i in items if i.slot in OPTIONAL_SLOTS]
            if not optional:
                break  # cannot fix in code; the code check will record the overrun
            drop = max(optional, key=lambda i: i.product.price)
            log.append({"action": "drop", "slot": drop.slot, "name": drop.product.name, "price": drop.product.price})
            items.remove(drop)

    return items, log


def build_guarded_outfit(
    request: str,
    gender: str,
    budget_inr: float,
    lists: dict[str, list[Product]],
    plan: Plan | None = None,
) -> tuple[Outfit, dict]:
    """Pick an outfit, then enforce the budget in code.

    plan=None  -> V1.5: V1's prompt plus the budget guardrail.
    plan=Plan  -> V2: adds the formality hint from the planner.
    """
    message = build_user_message(request, gender, budget_inr, lists)
    if plan is not None:
        message = FORMALITY_HINT.format(level=plan.formality) + "\n\n" + message
    llm = pick_outfit(message, purpose="stylist_v2" if plan is not None else "stylist_v15")

    items, unresolved = _resolve(llm.parsed, lists)
    model_total = sum(i.product.price for i in items)
    items, guardrail_log = enforce_budget(items, budget_inr, lists)

    outfit = Outfit(
        request=request,
        gender=gender,
        budget_inr=budget_inr,
        items=items,
        unresolved_ids=unresolved,
        llm=llm,
    )
    extras = {
        "guardrail_log": guardrail_log,
        "model_total_inr": model_total,
    }
    return outfit, extras
