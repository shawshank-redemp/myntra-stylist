"""V2 planner: one short LLM call turns a request into a formality level and
clothing keywords. The keywords drive the TF-IDF shortlist in place of the raw request.
"""
from __future__ import annotations

from dataclasses import dataclass

from llm import LLMResult, complete

PLANNER_SYSTEM_PROMPT = """You classify a clothing request for an Indian fashion store.

Return:
- formality: integer 1 to 5.
  1 = gym, beach, very casual
  2 = casual weekend, travel, relaxed outings
  3 = date night, college, smart casual
  4 = office, corporate, client meetings
  5 = wedding, job interview, formal event
- keywords: 8 to 12 concrete clothing item names that would suit the request, lowercase, no colours, no brands.
  Example: "wedding reception, classic" -> "bandhgala, kurta, nehru jacket, sherwani, formal trousers, loafers, oxfords"

Reply with ONLY a JSON object: {"formality": 1-5, "keywords": ["...", "..."]}"""


@dataclass
class Plan:
    formality: int
    keywords: list[str]
    llm: LLMResult

    @property
    def query(self) -> str:
        return " ".join(self.keywords)


def plan_request(request: str) -> Plan:
    llm = complete(PLANNER_SYSTEM_PROMPT, f"Request: {request}", purpose="planner")
    parsed = llm.parsed

    try:
        formality = max(1, min(5, int(round(float(parsed["formality"])))))
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"planner returned no usable formality: {parsed!r}")

    raw_keywords = parsed.get("keywords") or []
    if not isinstance(raw_keywords, list):
        raise ValueError(f"planner keywords are not a list: {raw_keywords!r}")
    keywords = [str(k).strip().lower() for k in raw_keywords if str(k).strip()][:12]
    if not keywords:
        raise ValueError("planner returned no keywords")
    return Plan(formality=formality, keywords=keywords, llm=llm)
