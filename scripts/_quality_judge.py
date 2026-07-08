"""LLM-judge rubric scoring for routing-quality benchmarks.

Uses the same FRONTIER_MODEL configured for the comparison run as the judge,
so a single API key/model covers both the "frontier answer" and "judge the
answer" roles. This keeps the benchmark self-contained (no second model
subscription needed) at the cost of the judge being the same model family
being compared against -- documented as a known limitation in the reports.
"""
from __future__ import annotations

import json
import re

from openai import OpenAI

from _benchmark_chat import chat_frontier

RUBRIC_CRITERIA = (
    "code_grounding",
    "correctness",
    "actionability",
    "no_hallucination",
    "completeness",
)

RUBRIC_DESCRIPTIONS = {
    "code_grounding": "Cites specific functions, variables, or behaviors from the pinned code (not generic advice that could apply to any RAG project).",
    "correctness": "Identifies a real limitation/behavior in the pinned code, or gives technically accurate reasoning about it.",
    "actionability": "Gives a concrete next step or fix tied to the actual code, not just abstract commentary.",
    "no_hallucination": "Does not invent functions, modules, or APIs that are not present in the pinned code.",
    "completeness": "Addresses all parts of the task/question asked.",
}

JUDGE_SYSTEM_PROMPT = (
    "You are a GRADER, not a coding assistant. You will be shown (1) pinned source code, "
    "(2) a task/question that was given to a *different* AI assistant, and (3) that "
    "assistant's response. Your ONLY job is to grade the response in <response_to_grade> "
    "against 5 criteria below. Do NOT answer the task/question yourself, do NOT produce your "
    "own analysis of the code -- only evaluate the given response.\n\n"
    "Score each criterion 1-5 (1=poor/absent, 3=partial, 5=excellent). Be strict: generic "
    "advice that does not engage with the specific pinned code should score low on "
    "code_grounding and actionability even if it sounds reasonable in general.\n\n"
    "Criteria:\n"
    + "\n".join(f"- {k}: {v}" for k, v in RUBRIC_DESCRIPTIONS.items())
)

JSON_SCHEMA_REMINDER = (
    'Output ONLY a JSON object with exactly these keys (no other keys, no prose outside '
    "the JSON): "
    '{"code_grounding": <1-5 integer>, "correctness": <1-5 integer>, '
    '"actionability": <1-5 integer>, "no_hallucination": <1-5 integer>, '
    '"completeness": <1-5 integer>, "notes": "<one sentence about the RESPONSE being '
    'graded, not about the code>"}'
)

JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _parse_judge_json(text: str) -> dict:
    match = JSON_OBJECT_RE.search(text)
    if not match:
        raise ValueError(f"Judge response did not contain a JSON object: {text[:200]!r}")
    parsed = json.loads(match.group(0))
    if not any(k in parsed for k in RUBRIC_CRITERIA):
        raise ValueError(
            f"Judge response JSON has none of the expected rubric keys "
            f"(likely answered the task instead of grading it): {text[:300]!r}"
        )
    return parsed


def score_response(
    client: OpenAI,
    judge_model: str,
    pinned_code: str,
    task_question: str,
    response_text: str,
    max_code_chars: int = 6000,
) -> dict:
    """Score one (task, response) pair against the pinned code using the judge model.

    Returns a dict with each RUBRIC_CRITERIA key (1-5), "total" (sum, max 25),
    "max_total", "notes", and "error" (set if judging failed, in which case
    scores default to None so callers can distinguish "scored 0" from
    "judging failed").
    """
    code_excerpt = pinned_code[:max_code_chars]
    user_content = (
        f"<pinned_code>\n```python\n{code_excerpt}\n```\n</pinned_code>\n\n"
        f"<task_question>\n{task_question}\n</task_question>\n\n"
        f"<response_to_grade>\n{response_text}\n</response_to_grade>\n\n"
        f"{JSON_SCHEMA_REMINDER}"
    )
    try:
        row = chat_frontier(
            client,
            judge_model,
            [
                {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            # Reasoning-style judge models spend part of the budget on hidden
            # reasoning tokens before the visible JSON -- keep this generous
            # (see chat_frontier docstring) or responses come back empty.
            max_tokens=1200,
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        text = row["response_text"]
        parsed = _parse_judge_json(text)
        scores = {k: int(parsed.get(k, 0)) for k in RUBRIC_CRITERIA}
        total = sum(scores.values())
        return {
            **scores,
            "total": total,
            "max_total": len(RUBRIC_CRITERIA) * 5,
            "notes": parsed.get("notes", ""),
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - benchmark tooling, surface any failure
        return {
            **{k: None for k in RUBRIC_CRITERIA},
            "total": None,
            "max_total": len(RUBRIC_CRITERIA) * 5,
            "notes": "",
            "error": str(exc),
        }


def aggregate_quality_ratio(self_hosted_scores: list[dict], frontier_scores: list[dict]) -> dict:
    """Compute an aggregate quality_ratio = sum(self-hosted totals) / sum(frontier totals)."""
    sh_totals = [s["total"] for s in self_hosted_scores if s.get("total") is not None]
    fr_totals = [s["total"] for s in frontier_scores if s.get("total") is not None]
    sh_sum = sum(sh_totals)
    fr_sum = sum(fr_totals)
    return {
        "self_hosted_total": sh_sum,
        "self_hosted_max_possible": len(RUBRIC_CRITERIA) * 5 * len(sh_totals),
        "frontier_total": fr_sum,
        "frontier_max_possible": len(RUBRIC_CRITERIA) * 5 * len(fr_totals),
        "quality_ratio": round(sh_sum / fr_sum, 3) if fr_sum else None,
        "scored_pairs": min(len(sh_totals), len(fr_totals)),
    }
