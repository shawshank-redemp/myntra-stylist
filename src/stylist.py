"""Phase 2: Stylist V1. Request + gender + budget -> outfit.

Step 1 (code): gender/budget filter and TF-IDF shortlist (shortlist.py).
Step 2 (LLM): pick one item per slot from the shortlist (llm.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from catalog import Product, load_catalog
from llm import LLMResult, build_user_message, pick_outfit
from shortlist import shortlist

SLOTS = ("top", "bottom", "one_piece", "footwear", "accessory")


@dataclass
class OutfitItem:
    slot: str
    product: Product
    reason: str


@dataclass
class Outfit:
    request: str
    gender: str
    budget_inr: float
    items: list[OutfitItem] = field(default_factory=list)
    unresolved_ids: list[str] = field(default_factory=list)  # ids the model returned that were not in the shortlist
    llm: LLMResult | None = None

    @property
    def total_inr(self) -> float:
        return sum(item.product.price for item in self.items)

    @property
    def within_budget(self) -> bool:
        return self.total_inr <= self.budget_inr


def _resolve(
    parsed: dict,
    shortlists: dict[str, list[Product]],
) -> tuple[list[OutfitItem], list[str]]:
    """Map the model's ids back to catalog products. Ids not in the shortlist are
    reported, never silently accepted; Phase 4's code checks rely on this."""
    by_id = {p.id: p for items in shortlists.values() for p in items}
    id_keys = {
        "top": "top_id",
        "bottom": "bottom_id",
        "one_piece": "one_piece_id",
        "footwear": "footwear_id",
        "accessory": "accessory_id",
    }
    reasons = parsed.get("reasons") or {}
    items: list[OutfitItem] = []
    unresolved: list[str] = []
    for slot, key in id_keys.items():
        raw_id = parsed.get(key)
        if raw_id in (None, "", "null"):
            continue
        product = by_id.get(str(raw_id))
        if product is None:
            unresolved.append(f"{key}={raw_id}")
            continue
        items.append(OutfitItem(slot=slot, product=product, reason=str(reasons.get(slot, ""))))
    return items, unresolved


def build_outfit(request: str, gender: str, budget_inr: float, products: list[Product] | None = None) -> Outfit:
    if products is None:
        products, _ = load_catalog()

    lists = shortlist(request, gender, budget_inr, products)
    message = build_user_message(request, gender, budget_inr, lists)
    llm = pick_outfit(message, purpose="stylist_v1")

    items, unresolved = _resolve(llm.parsed, lists)
    return Outfit(
        request=request,
        gender=gender,
        budget_inr=budget_inr,
        items=items,
        unresolved_ids=unresolved,
        llm=llm,
    )


if __name__ == "__main__":
    import sys

    text = sys.argv[1] if len(sys.argv) > 1 else "casual weekend minimal"
    outfit = build_outfit(text, "female", 5000)
    for item in outfit.items:
        print(f"{item.slot:<10} {item.product.name} ({item.product.brand}) Rs {item.product.price:.0f}  - {item.reason}")
    print(f"Total Rs {outfit.total_inr:.0f} of Rs {outfit.budget_inr:.0f}")
    if outfit.unresolved_ids:
        print("Unresolved:", outfit.unresolved_ids)
