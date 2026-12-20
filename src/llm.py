"""LLM calls for the stylist and the judge.

Provider choice (first key found wins):
  - ANTHROPIC_API_KEY -> Anthropic, default model claude-haiku-5-5
  - GEMINI_API_KEY    -> Google Gemini, default model gemini-3.5-flash-lite
  - OPENAI_API_KEY    -> OpenAI, default model gpt-4o-mini
MODEL in .env overrides the model name for whichever provider is used.
Temperature is 0 everywhere.

Throttling: calls are spaced at least THROTTLE_SECONDS apart (default 6.5s,
about 9 requests a minute, under the Gemini free-tier limit for flash models).
Rate-limit and transient server errors are retried with backoff.

Every call's latency and token counts are appended to logs/llm_calls.jsonl.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "logs" / "llm_calls.jsonl"

DEFAULT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4o-mini",
}

# USD per million tokens (input, output). Used only for the cost estimate; update
# if pricing changes. Models not listed estimate as None.
PRICE_PER_MTOK = {
    "claude-haiku-5-5": (1.00, 5.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gpt-4o-mini": (0.15, 0.60),
}

THROTTLE_SECONDS = float(os.getenv("THROTTLE_SECONDS", "6.5"))
MAX_ATTEMPTS = 6
RETRYABLE_MARKERS = ("429", "RESOURCE_EXHAUSTED", "rate limit", "503", "UNAVAILABLE", "500", "overloaded")

SYSTEM_PROMPT = """You are an outfit stylist for Indian shoppers, choosing from a fixed shortlist of real products.

Rules:
- Pick ONLY ids that appear in the shortlists. Never invent an id.
- A complete outfit is either (top + bottom) OR one one-piece. If you choose a one-piece, set top_id and bottom_id to null.
- Footwear and accessory are optional. Choose them only when a shortlist item clearly suits the occasion; otherwise use null.
- The total price of every chosen item must be within the budget.
- Match the occasion and style in the request. Keep colours and formality consistent.
- Give a one-line reason for each chosen item.

Reply with ONLY a JSON object, no prose, in this shape:
{"top_id": "...|null", "bottom_id": "...|null", "one_piece_id": "...|null",
 "footwear_id": "...|null", "accessory_id": "...|null",
 "reasons": {"top": "...", "bottom": "...", "one_piece": "...", "footwear": "...", "accessory": "..."}}
Include a reason only for slots you filled."""


@dataclass
class LLMResult:
    raw_text: str
    parsed: dict
    provider: str
    model: str
    latency_s: float
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None
    attempts: int = 1


def load_settings() -> dict:
    load_dotenv(ROOT / ".env")
    if os.getenv("ANTHROPIC_API_KEY"):
        provider, key = "anthropic", os.environ["ANTHROPIC_API_KEY"]
    elif os.getenv("GEMINI_API_KEY"):
        provider, key = "gemini", os.environ["GEMINI_API_KEY"]
    elif os.getenv("OPENAI_API_KEY"):
        provider, key = "openai", os.environ["OPENAI_API_KEY"]
    else:
        raise RuntimeError(
            "No API key found. Set ANTHROPIC_API_KEY, GEMINI_API_KEY or "
            "OPENAI_API_KEY in .env (see .env.example)."
        )
    model = os.getenv("MODEL") or DEFAULT_MODELS[provider]
    return {"provider": provider, "api_key": key, "model": model}


def build_user_message(request: str, gender: str, budget_inr: float, shortlists: dict) -> str:
    lines = [
        f"Request: {request}",
        f"Gender: {gender}",
        f"Budget (INR, total for all chosen items): {budget_inr:.0f}",
        "",
        "Shortlists (id | name | brand | price INR | colour):",
    ]
    for category, items in shortlists.items():
        lines.append(f"\n[{category}]")
        if not items:
            lines.append("(none)")
        for p in items:
            lines.append(f"{p.id} | {p.name} | {p.brand} | {p.price:.0f} | {p.colour}")
    lines.append("\nReturn the JSON object now.")
    return "\n".join(lines)


def parse_json_object(text: str) -> dict:
    """Decode the first JSON object in the model's reply.

    Decodes from the first '{' and stops at the end of that object, so trailing
    text or a second brace after it does not break the parse.
    """
    start = text.find("{")
    if start < 0:
        raise ValueError(f"No JSON object in model reply: {text[:200]!r}")
    obj, _ = json.JSONDecoder().raw_decode(text, start)
    if not isinstance(obj, dict):
        raise ValueError(f"Model reply is not a JSON object: {text[:200]!r}")
    return obj


REPAIR_INSTRUCTION = (
    "Your previous reply could not be parsed as a single JSON object. "
    "Reply again with only the JSON object described in the instructions, "
    "with no other text before or after it.\n\nPrevious reply:\n"
)


def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    if model not in PRICE_PER_MTOK:
        return None
    price_in, price_out = PRICE_PER_MTOK[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def _call_anthropic(settings: dict, system: str, user_message: str) -> tuple[str, int, int]:
    import anthropic

    client = anthropic.Anthropic(api_key=settings["api_key"])
    response = client.messages.create(
        model=settings["model"],
        max_tokens=1024,
        temperature=0,
        system=system,
        messages=[{"role": "user", "content": user_message}],
    )
    text = "".join(block.text for block in response.content if block.type == "text")
    return text, response.usage.input_tokens, response.usage.output_tokens


def _call_gemini(settings: dict, system: str, user_message: str) -> tuple[str, int, int]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings["api_key"])
    response = client.models.generate_content(
        model=settings["model"],
        contents=user_message,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            response_mime_type="application/json",
        ),
    )
    usage = response.usage_metadata
    return (response.text or ""), usage.prompt_token_count or 0, usage.candidates_token_count or 0


def _call_openai(settings: dict, system: str, user_message: str) -> tuple[str, int, int]:
    from openai import OpenAI

    client = OpenAI(api_key=settings["api_key"])
    response = client.chat.completions.create(
        model=settings["model"],
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ],
    )
    text = response.choices[0].message.content or ""
    return text, response.usage.prompt_tokens, response.usage.completion_tokens


_CALLS = {"anthropic": _call_anthropic, "gemini": _call_gemini, "openai": _call_openai}
_last_call_at = 0.0


def _throttle() -> None:
    global _last_call_at
    wait = THROTTLE_SECONDS - (time.monotonic() - _last_call_at)
    if wait > 0:
        time.sleep(wait)
    _last_call_at = time.monotonic()


def log_call(result: LLMResult, purpose: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), "purpose": purpose, **asdict(result)}
    record.pop("raw_text", None)
    record.pop("parsed", None)
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def complete(system: str, user_message: str, purpose: str = "call") -> LLMResult:
    """One throttled, retried LLM call that must return a JSON object.

    If the reply is not parseable JSON, one repair call is made: the model gets its
    own bad reply back and is asked for the object again. Only one repair is allowed.
    """
    settings = load_settings()
    call = _CALLS[settings["provider"]]

    attempts = 0
    repaired = False
    total_in = total_out = 0
    total_latency = 0.0

    def _call_with_retries(message: str) -> tuple[str, int, int, float]:
        nonlocal attempts
        while True:
            attempts += 1
            _throttle()
            started = time.perf_counter()
            try:
                text, n_in, n_out = call(settings, system, message)
                return text, n_in, n_out, time.perf_counter() - started
            except Exception as err:  # SDK-specific error types differ per provider
                retryable = any(marker in str(err) for marker in RETRYABLE_MARKERS)
                if not retryable or attempts >= MAX_ATTEMPTS:
                    raise
                backoff = min(60.0, 10.0 * attempts)
                print(f"  [retry {attempts}/{MAX_ATTEMPTS}] {purpose}: rate/server error, waiting {backoff:.0f}s")
                time.sleep(backoff)

    text, n_in, n_out, elapsed = _call_with_retries(user_message)
    total_in, total_out, total_latency = n_in, n_out, elapsed
    try:
        parsed = parse_json_object(text)
    except ValueError:
        repaired = True
        print(f"  [repair] {purpose}: reply was not valid JSON, asking once for a clean reply")
        text, n_in, n_out, elapsed = _call_with_retries(
            user_message + "\n\n" + REPAIR_INSTRUCTION + text[:4000]
        )
        total_in += n_in
        total_out += n_out
        total_latency += elapsed
        parsed = parse_json_object(text)  # a second failure is reported as a model error

    latency = total_latency
    input_tokens, output_tokens = total_in, total_out

    result = LLMResult(
        raw_text=text,
        parsed=parsed,
        provider=settings["provider"],
        model=settings["model"],
        latency_s=round(latency, 3),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=_estimate_cost(settings["model"], input_tokens, output_tokens),
        attempts=attempts,
    )
    log_call(result, purpose)
    return result


def pick_outfit(user_message: str, purpose: str = "stylist") -> LLMResult:
    return complete(SYSTEM_PROMPT, user_message, purpose)
