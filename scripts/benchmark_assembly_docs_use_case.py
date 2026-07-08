#!/usr/bin/env python3
"""
Benchmark Ask/Plan for an assembly-instruction document assistant (IKEA-style manuals),
grounded in a real pinned chunking/ingestion fixture rather than free-form architecture
questions.

Every prompt re-sends the same pinned fixture source (`benchmarks/fixtures/
assembly_pdf_chunker.py`) plus sample doc chunks as a stable prefix, and asks a
task that requires reading that code -- this is what actually exercises prefix
caching (shared prefix, varying suffix) and lets us score routing *quality*
(via an LLM-judge rubric), not just cost, versus a frontier comparison.

See docs/ROUTING_QUALITY.md for how these numbers feed the routing decision.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _benchmark_chat import (
    FRONTIER_PRICING,
    chat_frontier,
    chat_vllm,
    estimate_api_cost,
    get_frontier_client_and_model,
)
from _metrics import fetch_metrics_snapshot
from _quality_judge import aggregate_quality_ratio, score_response
from _vllm_env import api_base, load_project_env, project_root, served_model

USE_CASE_NAME = "Assembly instruction document assistant (flat-pack manuals, IKEA-style)"
FIXTURE_PATH = "benchmarks/fixtures/assembly_pdf_chunker.py"
RESULTS_FILE = "assembly_docs_use_case_results.json"
SELF_HOSTED_HOURLY = 0.44

# Quality gate used in docs/ROUTING_QUALITY.md -- keep in sync.
QUALITY_ROUTING_THRESHOLD = 0.85

SAMPLE_DOC_CHUNKS = [
    "Step 3: Attach panel A to side rail B using screws (4x). Do not tighten fully until step 7.",
    "Warning: Two people required to lift unit. Maximum shelf load 15 kg per level.",
    "Part list: 12x wood screw 4x40mm, 8x dowel 8x30mm, 1x hex key 4mm, 2x cam lock.",
    "Diagram note: Front panel orientation — arrow marks must face upward toward top rail.",
]

PROJECT_BRIEF = """
Project: Document-grounded assistant for flat-pack furniture assembly instruction PDFs
(public manuals, IKEA-style). Users ask natural-language questions; the system finds
relevant steps and warnings from ingested documents and answers with citations.

Constraints:
- ~500 PDF manuals, mixed text + diagrams
- Deploy on AWS (Bedrock optional for generation; you control search/retrieval stack)
- POC budget; latency target under 5s for Ask/Plan responses
""".strip()

SYSTEM_PROMPT = (
    "You are a senior ML engineer reviewing a teammate's POC ingestion/chunking code "
    "for a document-grounded assistant. Answer by reading and reasoning about the "
    "pinned code below -- do not give generic RAG advice that ignores it. Be concise "
    "and reference specific function names, patterns, or line behavior.\n\n"
    f"{PROJECT_BRIEF}"
)

# Code-grounded prompts: each requires reading the pinned fixture, not just
# general RAG/AWS knowledge. This is the fix for "no repeated large context /
# no deep code-reading" feedback on the original architecture-only prompts.
PLAN_PROMPTS = [
    "Given this chunker, map each function to the 5-component pipeline (ingest -> chunk -> "
    "embed -> retrieve -> generate). Which pipeline stages have no implementation at all?",
    "Why would `chunk_by_step` + `extract_pages` fail to retrieve the diagram note about "
    "front panel orientation if that note lives inside the diagram artwork on a "
    "diagram-heavy page? Trace through both functions to explain the failure.",
    "What metadata fields should `enrich_metadata` add so a query like 'what's the max "
    "shelf load warning for step 3' can be answered from metadata alone? Reference the "
    "specific gaps in the current implementation.",
    "Given this code and ~500 docs, compare Amazon OpenSearch vs pgvector as the real "
    "implementation behind `build_index`/`search`. Table format OK, but tie each row to "
    "what those two placeholder functions would need to do differently.",
    "List the top 5 risks in shipping this POC code to production, each tied to a "
    "specific KNOWN GAP already documented in the file (not generic RAG risks).",
    "Draft a 2-week POC plan: week 1 fixes chunker gaps, week 2 wires real retrieval. "
    "Reference the specific functions each week's work touches.",
]


def load_fixture_source() -> str:
    path = project_root() / FIXTURE_PATH
    return path.read_text()


def build_messages(fixture_source: str, task: str) -> list[dict]:
    doc_context = "\n".join(f"- {c}" for c in SAMPLE_DOC_CHUNKS)
    user_content = (
        f"Pinned chunker source ({FIXTURE_PATH}):\n```python\n{fixture_source}\n```\n\n"
        f"Sample ingested doc chunks:\n{doc_context}\n\n"
        f"Task: {task}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def run_plan_suite(run_fn, label: str, fixture_source: str, max_tokens: int = 3000) -> dict:
    results = []
    total_pt = total_ct = 0
    total_elapsed = 0.0
    for i, prompt in enumerate(PLAN_PROMPTS):
        messages = build_messages(fixture_source, prompt)
        row = run_fn(messages, max_tokens)
        if row.get("response_chars", 0) == 0:
            print(
                f"    WARNING: empty response for prompt {i + 1}/{len(PLAN_PROMPTS)} "
                f"(reasoning_tokens={row.get('reasoning_tokens', 'n/a')}, "
                f"completion_tokens={row.get('completion_tokens')}) -- raise max_tokens",
                file=sys.stderr,
            )
        row["index"] = i
        row["prompt_preview"] = prompt[:120]
        row["prompt_full"] = prompt
        results.append(row)
        total_pt += row["prompt_tokens"]
        total_ct += row["completion_tokens"]
        total_elapsed += row["elapsed_s"]
        print(f"    [{label}] {i + 1}/{len(PLAN_PROMPTS)} {row['elapsed_s']}s, tokens={row['total_tokens']}")
    return {
        "backend": label,
        "request_count": len(results),
        "total_elapsed_s": round(total_elapsed, 3),
        "avg_elapsed_s": round(total_elapsed / len(results), 3),
        "avg_prompt_tokens": round(total_pt / len(results), 1),
        "total_prompt_tokens": total_pt,
        "total_completion_tokens": total_ct,
        "total_tokens": total_pt + total_ct,
        "requests": results,
    }


def run_vllm_efficiency_extras(session: requests.Session, fixture_source: str) -> dict:
    """Prefix-cache + batching measurements using the *real* pinned fixture as the
    shared prefix, instead of a small synthetic project brief. This is the T2
    evidence tier described in docs/ROUTING_QUALITY.md."""
    cold_messages = build_messages(fixture_source, "Summarize this chunker's approach in one paragraph.")
    warm_messages = build_messages(fixture_source, "List three function names in this file and one gap each, in one line per function.")

    cold = chat_vllm(session, cold_messages, max_tokens=128)
    warm = chat_vllm(session, warm_messages, max_tokens=128)

    def one(i: int) -> dict:
        messages = build_messages(fixture_source, PLAN_PROMPTS[i])
        return chat_vllm(session, messages, max_tokens=128)

    concurrent_prompts = list(range(min(3, len(PLAN_PROMPTS))))
    import time

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(concurrent_prompts)) as pool:
        concurrent = list(pool.map(one, concurrent_prompts))
    wall = time.perf_counter() - t0
    seq = sum(r["elapsed_s"] for r in concurrent)

    metrics_before = fetch_metrics_snapshot()
    metrics_after = fetch_metrics_snapshot()

    return {
        "evidence_tier": "T2 (real pinned code fixture, shared prefix across prompts)",
        "pinned_code_chars": len(fixture_source),
        "prefix_cache": {
            "cold_elapsed_s": cold["elapsed_s"],
            "cold_prompt_tokens": cold["prompt_tokens"],
            "warm_elapsed_s": warm["elapsed_s"],
            "warm_prompt_tokens": warm["prompt_tokens"],
            "speedup": round(cold["elapsed_s"] / warm["elapsed_s"], 2) if warm["elapsed_s"] else None,
        },
        "continuous_batching": {
            "concurrency": len(concurrent_prompts),
            "wall_elapsed_s": round(wall, 3),
            "sequential_sum_s": round(seq, 3),
            "speedup": round(seq / wall, 2) if wall else None,
        },
        "prometheus": {
            "prefix_hit_rate_before": metrics_before["derived"].get("prefix_cache_hit_rate"),
            "prefix_hit_rate_after": metrics_after["derived"].get("prefix_cache_hit_rate"),
            "kv_cache_peak_note": "See benchmarks/kv_cache_results.json from efficiency suite",
        },
    }


def run_quality_scoring(
    judge_client,
    judge_model: str,
    fixture_source: str,
    self_hosted: dict,
    frontier: dict | None,
) -> dict | None:
    """Score every self-hosted and frontier response with the LLM-judge rubric,
    then compute an aggregate quality_ratio for the routing decision."""
    if judge_client is None or not frontier or "error" in frontier:
        return None

    print("\n--- Scoring responses with LLM-judge rubric")
    sh_scores = []
    fr_scores = []
    for sh_row, fr_row in zip(self_hosted["requests"], frontier["requests"]):
        task = sh_row["prompt_full"]
        sh_score = score_response(judge_client, judge_model, fixture_source, task, sh_row["response_text"])
        fr_score = score_response(judge_client, judge_model, fixture_source, task, fr_row["response_text"])
        sh_score["index"] = sh_row["index"]
        fr_score["index"] = fr_row["index"]
        sh_scores.append(sh_score)
        fr_scores.append(fr_score)
        print(
            f"    [{sh_row['index'] + 1}/{len(self_hosted['requests'])}] "
            f"self-hosted={sh_score.get('total')}/25 frontier={fr_score.get('total')}/25"
        )

    aggregate = aggregate_quality_ratio(sh_scores, fr_scores)
    return {
        "judge_model": judge_model,
        "rubric_max_per_response": 25,
        "self_hosted_scores": sh_scores,
        "frontier_scores": fr_scores,
        "aggregate": aggregate,
    }


def build_routing_recommendation(quality: dict | None) -> dict:
    if not quality or quality["aggregate"].get("quality_ratio") is None:
        return {
            "verdict": "unscored",
            "reason": "Quality scoring requires OPENAI_API_KEY (used as both frontier "
            "comparison and judge). Re-run with OPENAI_API_KEY set to compute a "
            "routing recommendation.",
            "threshold": QUALITY_ROUTING_THRESHOLD,
        }
    ratio = quality["aggregate"]["quality_ratio"]
    passes = ratio >= QUALITY_ROUTING_THRESHOLD
    return {
        "verdict": "route_to_self_hosted" if passes else "route_to_frontier",
        "quality_ratio": ratio,
        "threshold": QUALITY_ROUTING_THRESHOLD,
        "reason": (
            f"Self-hosted scored {ratio:.0%} of frontier on the code-grounded rubric, "
            f"{'meeting' if passes else 'below'} the {QUALITY_ROUTING_THRESHOLD:.0%} gate "
            "for routing this task class to self-hosted Ask."
        ),
    }


def main() -> int:
    load_project_env()
    print(f"==> Use-case benchmark: {USE_CASE_NAME}")
    print("    Phase: Ask / Plan (pre-implementation), code-grounded on pinned fixture")
    print(f"    Self-hosted: {api_base()}")
    print(f"    Fixture: {FIXTURE_PATH}")

    fixture_source = load_fixture_source()
    print(f"    Pinned code: {len(fixture_source)} chars (~{len(fixture_source) // 4} tokens)")

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    metrics_start = fetch_metrics_snapshot()

    print("\n--- Self-hosted Qwen (Ask/Plan, code-grounded)")
    vllm_results = run_plan_suite(lambda m, mt: chat_vllm(session, m, max_tokens=mt), served_model(), fixture_source)

    frontier_client, frontier_model = get_frontier_client_and_model()
    frontier_results = None

    if frontier_client:
        print(f"\n--- Frontier OpenAI ({frontier_model})")
        try:
            frontier_results = run_plan_suite(
                lambda m, mt: chat_frontier(frontier_client, frontier_model, m, max_tokens=mt),
                frontier_model,
                fixture_source,
            )
        except Exception as exc:
            print(f"    WARNING: frontier run failed: {exc}", file=sys.stderr)
            frontier_results = {"error": str(exc), "backend": frontier_model}
    else:
        print("\n--- Frontier skipped (set OPENAI_API_KEY in .env to compare + enable quality scoring)")

    print("\n--- vLLM efficiency during code-grounded workload (T2 evidence)")
    efficiency = run_vllm_efficiency_extras(session, fixture_source)
    metrics_end = fetch_metrics_snapshot()

    quality = run_quality_scoring(frontier_client, frontier_model, fixture_source, vllm_results, frontier_results)
    routing_recommendation = build_routing_recommendation(quality)

    pricing = FRONTIER_PRICING["gpt-5.5"]
    vllm_api_equivalent = estimate_api_cost(
        vllm_results["total_prompt_tokens"],
        vllm_results["total_completion_tokens"],
        pricing,
    )
    gpu_time_hours = vllm_results["total_elapsed_s"] / 3600
    gpu_marginal = gpu_time_hours * SELF_HOSTED_HOURLY

    comparison = {
        "use_case": USE_CASE_NAME,
        "phase": "Ask / Plan (pre-implementation), code-grounded on pinned fixture",
        "self_hosted": {
            **vllm_results,
            "estimated_gpt55_equivalent_usd": round(vllm_api_equivalent, 4),
            "marginal_gpu_cost_this_run_usd": round(gpu_marginal, 4),
        },
    }
    if frontier_results and "error" not in frontier_results:
        frontier_cost = estimate_api_cost(
            frontier_results["total_prompt_tokens"],
            frontier_results["total_completion_tokens"],
            pricing,
        )
        comparison["frontier"] = {
            **frontier_results,
            "estimated_api_cost_usd": round(frontier_cost, 4),
        }
        comparison["delta"] = {
            "avg_latency_self_hosted_s": vllm_results["avg_elapsed_s"],
            "avg_latency_frontier_s": frontier_results["avg_elapsed_s"],
            "latency_ratio_frontier_over_selfhosted": round(
                frontier_results["avg_elapsed_s"] / vllm_results["avg_elapsed_s"], 2
            )
            if vllm_results["avg_elapsed_s"]
            else None,
            "cost_this_run_frontier_usd": round(frontier_cost, 4),
            "cost_this_run_selfhosted_marginal_usd": round(gpu_marginal, 4),
            "gpt55_equivalent_if_ask_on_frontier_usd": round(vllm_api_equivalent, 4),
        }
    else:
        comparison["frontier"] = frontier_results or {"skipped": "OPENAI_API_KEY not set"}
        comparison["delta"] = {
            "note": "Set OPENAI_API_KEY + FRONTIER_MODEL=gpt-5.5 for live GPT comparison and quality scoring",
            "gpt55_equivalent_if_ask_on_frontier_usd": round(vllm_api_equivalent, 4),
        }

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "endpoint": api_base(),
        "model_self_hosted": served_model(),
        "model_frontier": frontier_model,
        "fixture_path": FIXTURE_PATH,
        "fixture_chars": len(fixture_source),
        "comparison": comparison,
        "vllm_efficiency": efficiency,
        "quality_scores": quality,
        "routing_recommendation": routing_recommendation,
        "metrics": {"start": metrics_start["derived"], "end": metrics_end["derived"]},
        "benefits_beyond_cost": [
            "Data stays on your GPU — instruction PDFs and plans not sent to OpenAI for Ask/Plan",
            "Prefix caching speeds repeated pinned-code context (same fixture every prompt)",
            "Continuous batching helps parallel plan reviews or eval runs",
            "PagedAttention KV pool handles long document-chunk context in prompts",
            "Fixed GPU cost while iterating many plan prompts during POC design",
        ],
    }

    out_dir = project_root() / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / RESULTS_FILE
    out_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n==> Wrote {out_path}")

    if comparison.get("delta", {}).get("gpt55_equivalent_if_ask_on_frontier_usd"):
        eq = comparison["delta"]["gpt55_equivalent_if_ask_on_frontier_usd"]
        print(f"==> Same Ask/Plan on GPT-5.5 would cost ~${eq} API (this self-hosted run marginal GPU ~${gpu_marginal:.4f})")
    if quality:
        ratio = quality["aggregate"].get("quality_ratio")
        if ratio is not None:
            print(f"==> Quality ratio (self-hosted / frontier rubric score): {ratio:.0%}")
    print(f"==> Routing recommendation: {routing_recommendation['verdict']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
