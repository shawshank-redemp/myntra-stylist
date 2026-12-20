"""LLM judge: scores one outfit on occasion fit, style match and coherence (1-5),
and checks whether the pieces go together (western vs ethnic mixing, colour clashes).

The judge sees the request and the chosen items only. It does not see the
stylist's reasons, so it cannot be persuaded by the stylist's own justification.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from llm import LLMResult, complete

JUDGE_SYSTEM_PROMPT = """You are a fashion editor judging one outfit recommendation for a shopper.

Score each dimension from 1 (poor) to 5 (excellent) and give a one-line reason:
- occasion_fit: does the outfit suit the occasion in the request?
- style_match: does it match the requested style (minimal, bold, ethnic, streetwear, classic)? If the request names no style, judge whether the look is clean and wearable.
- coherence: do the pieces go together? Judge formality (a formal blazer with flip-flops is incoherent) and colours (clashing or muddled colour combinations score low).

Also check two yes/no questions:
- mixes_western_ethnic: true if the outfit mixes western and ethnic pieces in a way that does not work together (for example, a churidar with a denim jacket for a formal occasion). A simple top and bottom from the same family is not a mix.
- colour_clash: true if the colours of the chosen items clash visibly.

Reply with ONLY a JSON object, no prose, in this shape:
{"occasion_fit": {"score": 1-5, "reason": "..."},
 "style_match": {"score": 1-5, "reason": "..."},
 "coherence": {"score": 1-5, "reason": "..."},
 "mixes_western_ethnic": true or false,
 "colour_clash": true or false,
 "pieces_note": "one line on how the pieces work together"}"""


@dataclass
class JudgeResult:
    scores: dict[str, int]
    reasons: dict[str, str]
    mixes_western_ethnic: bool
    colour_clash: bool
    pieces_note: str
    llm: LLMResult
    extra: dict = field(default_factory=dict)

    @property
    def pieces_go_together(self) -> bool:
        return not self.mixes_western_ethnic and not self.colour_clash


def _clamp_score(value) -> int:
    try:
        return max(1, min(5, int(round(float(value)))))
    except (TypeError, ValueError):
        raise ValueError(f"judge score is not a number: {value!r}")


def build_judge_message(request: str, gender: str, budget_inr: float, items: list[dict]) -> str:
    lines = [
        f"Request: {request}",
        f"Gender: {gender}",
        f"Budget (INR): {budget_inr:.0f}",
        "",
        "Chosen items:",
    ]
    for item in items:
        lines.append(
            f"- {item['slot']}: {item['name']} | brand: {item['brand']} | "
            f"colour: {item['colour']} | price INR {item['price']:.0f}"
        )
    lines.append("\nReturn the JSON object now.")
    return "\n".join(lines)


def judge_outfit(request: str, gender: str, budget_inr: float, items: list[dict]) -> JudgeResult:
    llm = complete(JUDGE_SYSTEM_PROMPT, build_judge_message(request, gender, budget_inr, items), purpose="judge")
    parsed = llm.parsed
    dims = ("occasion_fit", "style_match", "coherence")
    scores = {d: _clamp_score(parsed[d]["score"]) for d in dims}
    reasons = {d: str(parsed[d].get("reason", "")) for d in dims}
    return JudgeResult(
        scores=scores,
        reasons=reasons,
        mixes_western_ethnic=bool(parsed.get("mixes_western_ethnic", False)),
        colour_clash=bool(parsed.get("colour_clash", False)),
        pieces_note=str(parsed.get("pieces_note", "")),
        llm=llm,
    )
