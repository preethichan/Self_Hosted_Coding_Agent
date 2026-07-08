"""Shared chat/cost helpers for the assembly-docs and test-plan use-case benchmarks."""
from __future__ import annotations

import time

import requests
from openai import BadRequestError, OpenAI

from _vllm_env import openai_base, served_model

# Public list pricing used as a proxy for "same prompts on frontier API".
# Keep in one place so every benchmark script quotes the same numbers.
FRONTIER_PRICING = {
    "gpt-5.5": {"input_per_1m": 5.0, "output_per_1m": 30.0, "label": "GPT-5.5 (frontier proxy)"},
}


def estimate_api_cost(prompt_tokens: int, completion_tokens: int, pricing: dict) -> float:
    return prompt_tokens / 1_000_000 * pricing["input_per_1m"] + completion_tokens / 1_000_000 * pricing["output_per_1m"]


def chat_vllm(session: requests.Session, messages: list[dict], max_tokens: int = 512, temperature: float = 0.2) -> dict:
    """Send one chat completion to the self-hosted vLLM endpoint."""
    url = f"{openai_base()}/chat/completions"
    payload = {
        "model": served_model(),
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    t0 = time.perf_counter()
    resp = session.post(url, json=payload, timeout=300)
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    data = resp.json()
    usage = data.get("usage") or {}
    text = (data["choices"][0]["message"].get("content") or "").strip()
    return {
        "elapsed_s": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
        "response_chars": len(text),
        "response_text": text,
        "response_preview": text[:400],
    }


def _is_unsupported_param(exc: BadRequestError, *names: str) -> bool:
    message = str(exc)
    return any(name in message for name in names) and "unsupported" in message.lower()


def _one_frontier_request(
    client: OpenAI,
    model: str,
    messages: list[dict],
    max_tokens: int,
    temperature: float,
    response_format: dict | None,
    reasoning_effort: str | None,
) -> tuple[object, float]:
    """One HTTP call, transparently adapting params for reasoning-style models.

    Reasoning-style frontier models (e.g. gpt-5.5) differ from classic chat
    models: they reject `max_tokens` (want `max_completion_tokens`) and
    reject any non-default `temperature` (only 1 is allowed). We try
    progressively more "reasoning-model-shaped" request bodies, catching
    only the specific unsupported-parameter 400s so a real error (bad API
    key, rate limit, etc.) still raises immediately.
    """
    base_kwargs = {"response_format": response_format} if response_format else {}
    attempts = [
        {"max_tokens": max_tokens, "temperature": temperature},
        {"max_completion_tokens": max_tokens, "reasoning_effort": reasoning_effort},
        {"max_completion_tokens": max_tokens},
    ]
    if not reasoning_effort:
        attempts = [a for a in attempts if "reasoning_effort" not in a]

    t0 = time.perf_counter()
    last_exc: BadRequestError | None = None
    for i, kwargs in enumerate(attempts):
        try:
            resp = client.chat.completions.create(model=model, messages=messages, **kwargs, **base_kwargs)
            return resp, time.perf_counter() - t0
        except BadRequestError as exc:
            is_last = i == len(attempts) - 1
            if is_last or not _is_unsupported_param(exc, "max_tokens", "temperature", "reasoning_effort"):
                raise
            last_exc = exc
    raise last_exc  # pragma: no cover - defensive, attempts list is never empty


def _usage_fields(resp) -> tuple[int, int, int]:
    usage = resp.usage
    pt = usage.prompt_tokens if usage else 0
    ct = usage.completion_tokens if usage else 0
    reasoning_tokens = 0
    if usage and getattr(usage, "completion_tokens_details", None):
        reasoning_tokens = getattr(usage.completion_tokens_details, "reasoning_tokens", 0) or 0
    return pt, ct, reasoning_tokens


def chat_frontier(
    client: OpenAI,
    model: str,
    messages: list[dict],
    max_tokens: int = 512,
    temperature: float = 0.2,
    response_format: dict | None = None,
    reasoning_effort: str | None = "low",
    max_retries: int = 3,
) -> dict:
    """Send one chat completion to a frontier OpenAI-compatible API.

    `max_completion_tokens` on reasoning-style models (e.g. gpt-5.5) covers
    *hidden* reasoning tokens too. Even with `reasoning_effort="low"`, some
    prompts can still spend the entire budget reasoning and return empty
    visible `content`. Silently accepting that would poison a multi-turn
    benchmark (an empty "assistant" turn gets fed back as context to every
    later turn), so on that specific signature -- empty content but
    completion_tokens pinned at the requested max -- we retry with a larger
    budget (doubling each time, capped at `max_retries`) instead of just
    warning and moving on.
    """
    budget = max_tokens
    elapsed_total = 0.0
    for attempt in range(max_retries + 1):
        resp, elapsed = _one_frontier_request(client, model, messages, budget, temperature, response_format, reasoning_effort)
        elapsed_total += elapsed
        text = (resp.choices[0].message.content or "").strip()
        pt, ct, reasoning_tokens = _usage_fields(resp)
        reasoning_exhausted = not text and reasoning_tokens > 0 and ct >= budget
        if not reasoning_exhausted or attempt == max_retries:
            return {
                "elapsed_s": round(elapsed_total, 3),
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "total_tokens": pt + ct,
                "reasoning_tokens": reasoning_tokens,
                "response_chars": len(text),
                "response_text": text,
                "response_preview": text[:400],
                "token_budget_used": budget,
                "retries": attempt,
            }
        budget *= 2  # noqa: PLW2901 - escalate and retry


def get_frontier_client_and_model() -> tuple[OpenAI | None, str]:
    """Return (client, model) if OPENAI_API_KEY is set, else (None, model)."""
    import os

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    frontier_model = os.environ.get("FRONTIER_MODEL", "gpt-5.5")
    if not api_key:
        return None, frontier_model
    return OpenAI(api_key=api_key), frontier_model
