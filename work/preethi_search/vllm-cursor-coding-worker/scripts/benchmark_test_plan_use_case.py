#!/usr/bin/env python3
"""
Multi-turn test-plan benchmark: pin one real function (`allocate_work_order` in
benchmarks/fixtures/work_order_allocator.py) and ask a *growing* sequence of
10 Ask-style prompts on it (explain -> edge cases -> mocks -> generate tests ->
find gaps -> add tests -> consolidate -> summarize), the same way a Cursor Ask
session accumulates context as you `@`-pin one file and keep asking follow-ups.

This is the T2/T3 "repeated large context across many prompts, context grows
with session volume" case the routing-quality benchmark was missing when it
only had independent architecture questions. Coverage of the final generated
pytest suite (scored separately by scripts/score_test_plan_coverage.py) is the
objective quality metric -- see docs/ROUTING_QUALITY.md.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _benchmark_chat import FRONTIER_PRICING, chat_frontier, chat_vllm, estimate_api_cost, get_frontier_client_and_model
from _extract_code import extract_largest_python_block, looks_like_pytest
from _metrics import fetch_metrics_snapshot
from _quality_judge import score_response
from _vllm_env import api_base, load_project_env, project_root, served_model

FIXTURE_PATH = "benchmarks/fixtures/work_order_allocator.py"
RESULTS_FILE = "test_plan_use_case_results.json"
# Turn indices (0-based) worth LLM-judge rubric scoring -- test generation,
# gap-filling, and consolidation, per the plan's "optional rubric scores".
JUDGED_TURN_INDICES = (4, 6, 8)

SYSTEM_PROMPT = (
    "You are pair-programming in an editor with one file pinned as context. "
    "Assume the pinned module is importable exactly as written, e.g. "
    "`from work_order_allocator import allocate_work_order, WorkOrder, InvalidSeverityError`. "
    "Answer each turn using ONLY what's in the pinned code plus the conversation so far -- "
    "do not invent functions or behavior not shown. When asked for tests, use pytest and put "
    "the full file content in a single fenced ```python code block."
)

# 10 sequential prompts on the SAME pinned function -- each later prompt depends
# on earlier turns (explanations, edge cases found, tests already written).
TURN_PROMPTS = [
    "Explain what `allocate_work_order` does, in plain language, covering all 5 documented rules.",
    "List every input edge case you can find (empty lists, boundary conditions, mixed severities, "
    "non-OPEN statuses). Be exhaustive.",
    "Which single branch in this function carries the highest business risk if it has a bug, and why?",
    "What pytest fixtures or mock objects (if any) would you set up before writing tests for this function?",
    "Generate a complete `test_work_order_allocator.py` pytest file covering the rules and edge cases "
    "you identified so far.",
    "Looking back at the tests you just wrote, which of the branches or edge cases from turn 2 are "
    "still NOT covered?",
    "Add tests for the duplicate-suppression branch (rule 2) and the closed/escalated-orders-are-ignored "
    "behavior, if not already covered.",
    "Add tests for the at-capacity rejection branch (rule 4), including the P1-override case described "
    "in the docstring. If you believe the P1-override case is unreachable given the function's actual "
    "branch order, say so explicitly instead of writing a test that can't pass.",
    "Consolidate everything into one final, complete `test_work_order_allocator.py` file that supersedes "
    "all earlier versions. This is the version that will be graded for coverage.",
    "In one paragraph, summarize your overall test strategy and its known gaps.",
]


def load_fixture_source() -> str:
    return (project_root() / FIXTURE_PATH).read_text()


def build_initial_user_message(fixture_source: str, first_prompt: str) -> str:
    return (
        f"Pinned file ({FIXTURE_PATH}):\n```python\n{fixture_source}\n```\n\n{first_prompt}"
    )


def run_session(run_fn, label: str, fixture_source: str) -> dict:
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    turns = []
    total_pt = total_ct = 0
    total_elapsed = 0.0

    for i, prompt in enumerate(TURN_PROMPTS):
        user_content = build_initial_user_message(fixture_source, prompt) if i == 0 else prompt
        messages.append({"role": "user", "content": user_content})
        # Frontier reasoning-effort=low models can still burn the whole budget on
        # hidden reasoning for analysis-heavy turns, so keep generous headroom
        # even on "short answer" turns (see _benchmark_chat.chat_frontier).
        max_tokens = 3500 if i in (4, 8) else 1500
        row = run_fn(messages, max_tokens)
        if row.get("response_chars", 0) == 0:
            print(
                f"    WARNING: empty response for turn {i + 1}/{len(TURN_PROMPTS)} "
                f"(reasoning_tokens={row.get('reasoning_tokens', 'n/a')}, "
                f"completion_tokens={row.get('completion_tokens')}) -- raise max_tokens",
                file=sys.stderr,
            )
        messages.append({"role": "assistant", "content": row["response_text"]})
        row["index"] = i
        row["prompt_preview"] = prompt[:120]
        row["prompt_full"] = prompt
        row["cumulative_history_messages"] = len(messages)
        turns.append(row)
        total_pt += row["prompt_tokens"]
        total_ct += row["completion_tokens"]
        total_elapsed += row["elapsed_s"]
        print(
            f"    [{label}] turn {i + 1}/{len(TURN_PROMPTS)} {row['elapsed_s']}s, "
            f"prompt_tokens={row['prompt_tokens']} (growing session)"
        )

    final_code, final_turn = pick_final_test_code(turns)

    return {
        "backend": label,
        "turn_count": len(turns),
        "total_elapsed_s": round(total_elapsed, 3),
        "avg_elapsed_s": round(total_elapsed / len(turns), 3),
        "total_prompt_tokens": total_pt,
        "total_completion_tokens": total_ct,
        "total_tokens": total_pt + total_ct,
        "turns": turns,
        "final_test_code": final_code,
        "final_test_code_source_turn": final_turn,
        "prefix_growth": {
            "turn1_prompt_tokens": turns[0]["prompt_tokens"],
            "turn1_elapsed_s": turns[0]["elapsed_s"],
            "turn10_prompt_tokens": turns[-1]["prompt_tokens"],
            "turn10_elapsed_s": turns[-1]["elapsed_s"],
            "note": (
                "prompt_tokens growing across turns reflects the accumulating pinned-code + "
                "conversation-history prefix that Cursor Ask sessions exhibit; latency here "
                "includes generation time so it is not a pure prefix-cache speedup signal on "
                "its own (see docs/ROUTING_QUALITY.md evidence tiers)."
            ),
        },
    }


def pick_final_test_code(turns: list[dict]) -> tuple[str | None, int | None]:
    """Prefer turn 9's ("consolidate") code block; fall back to the largest
    valid-looking pytest block across all turns if that one is missing/invalid."""
    consolidate_turn = turns[8] if len(turns) > 8 else None
    if consolidate_turn:
        code = extract_largest_python_block(consolidate_turn["response_text"])
        if code and looks_like_pytest(code):
            return code, consolidate_turn["index"]

    best_code = None
    best_turn = None
    best_len = -1
    for turn in turns:
        code = extract_largest_python_block(turn["response_text"])
        if code and looks_like_pytest(code) and len(code) > best_len:
            best_code, best_turn, best_len = code, turn["index"], len(code)
    return best_code, best_turn


def run_quality_scoring(judge_client, judge_model: str, fixture_source: str, self_hosted: dict, frontier: dict | None) -> dict | None:
    if judge_client is None or not frontier or "error" in frontier:
        return None
    print("\n--- Scoring judged turns (test-generation, gap-filling, consolidation) with LLM-judge rubric")
    sh_scores, fr_scores = [], []
    for idx in JUDGED_TURN_INDICES:
        sh_turn = self_hosted["turns"][idx]
        fr_turn = frontier["turns"][idx]
        sh_score = score_response(judge_client, judge_model, fixture_source, sh_turn["prompt_full"], sh_turn["response_text"])
        fr_score = score_response(judge_client, judge_model, fixture_source, fr_turn["prompt_full"], fr_turn["response_text"])
        sh_score["index"] = idx
        fr_score["index"] = idx
        sh_scores.append(sh_score)
        fr_scores.append(fr_score)
        print(f"    turn {idx + 1}: self-hosted={sh_score.get('total')}/25 frontier={fr_score.get('total')}/25")
    from _quality_judge import aggregate_quality_ratio

    return {
        "judge_model": judge_model,
        "judged_turn_indices": list(JUDGED_TURN_INDICES),
        "self_hosted_scores": sh_scores,
        "frontier_scores": fr_scores,
        "aggregate": aggregate_quality_ratio(sh_scores, fr_scores),
    }


def main() -> int:
    load_project_env()
    print("==> Test-plan use-case benchmark (multi-turn, pinned function)")
    print(f"    Self-hosted: {api_base()}")
    print(f"    Fixture: {FIXTURE_PATH}")

    fixture_source = load_fixture_source()
    print(f"    Pinned code: {len(fixture_source)} chars, {len(TURN_PROMPTS)} sequential turns")

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    metrics_start = fetch_metrics_snapshot()

    print("\n--- Self-hosted Qwen session")
    vllm_results = run_session(
        lambda msgs, max_tok: chat_vllm(session, msgs, max_tokens=max_tok),
        served_model(),
        fixture_source,
    )

    frontier_client, frontier_model = get_frontier_client_and_model()
    frontier_results = None
    if frontier_client:
        print(f"\n--- Frontier OpenAI ({frontier_model}) session")
        try:
            frontier_results = run_session(
                lambda msgs, max_tok: chat_frontier(frontier_client, frontier_model, msgs, max_tokens=max_tok),
                frontier_model,
                fixture_source,
            )
        except Exception as exc:
            print(f"    WARNING: frontier session failed: {exc}", file=sys.stderr)
            frontier_results = {"error": str(exc), "backend": frontier_model}
    else:
        print("\n--- Frontier skipped (set OPENAI_API_KEY in .env to compare + enable coverage/quality scoring)")

    metrics_end = fetch_metrics_snapshot()
    quality = run_quality_scoring(frontier_client, frontier_model, fixture_source, vllm_results, frontier_results)

    pricing = FRONTIER_PRICING["gpt-5.5"]
    vllm_api_equivalent = estimate_api_cost(vllm_results["total_prompt_tokens"], vllm_results["total_completion_tokens"], pricing)

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoint": api_base(),
        "model_self_hosted": served_model(),
        "model_frontier": frontier_model,
        "fixture_path": FIXTURE_PATH,
        "fixture_chars": len(fixture_source),
        "turn_prompts": TURN_PROMPTS,
        "self_hosted": {
            **vllm_results,
            "estimated_gpt55_equivalent_usd": round(vllm_api_equivalent, 4),
        },
        "frontier": None,
        "quality_scores": quality,
        "coverage": None,  # filled in by scripts/score_test_plan_coverage.py
        "metrics": {"start": metrics_start["derived"], "end": metrics_end["derived"]},
    }

    if frontier_results and "error" not in frontier_results:
        frontier_cost = estimate_api_cost(frontier_results["total_prompt_tokens"], frontier_results["total_completion_tokens"], pricing)
        report["frontier"] = {**frontier_results, "estimated_api_cost_usd": round(frontier_cost, 4)}
    else:
        report["frontier"] = frontier_results or {"skipped": "OPENAI_API_KEY not set"}

    out_path = project_root() / "benchmarks" / RESULTS_FILE
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n==> Wrote {out_path}")
    print("==> Next: python scripts/score_test_plan_coverage.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
