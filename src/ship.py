"""The path the app ships: V2 (planner + keyword shortlist + budget guardrail),
with a V1.5 fallback when the V2 outfit is incomplete.
"""
from __future__ import annotations

from evaluate import code_checks
from planner import plan_request
from shortlist import shortlist
from stylist_v2 import build_guarded_outfit, shortlist_v2


def build_app_outfit(request: str, gender: str, budget: float, products: list):
    """Ship path: V2 (planner + keyword shortlist + budget guardrail).

    If the V2 outfit is incomplete, fall back to the V1.5 path: raw request
    shortlist plus the budget guardrail, with no planner hint.
    Returns (outfit, served_by, plan).
    """
    plan = plan_request(request)
    outfit, _ = build_guarded_outfit(
        request, gender, budget, shortlist_v2(plan.query, gender, budget, products), plan=plan
    )
    if outfit.items and code_checks(outfit, gender)["complete"]:
        return outfit, "V2", plan
    outfit, _ = build_guarded_outfit(
        request, gender, budget, shortlist(request, gender, budget, products), plan=None
    )
    return outfit, "V1.5 fallback", plan
