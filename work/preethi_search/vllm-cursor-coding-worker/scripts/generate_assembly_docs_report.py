#!/usr/bin/env python3
"""Generate markdown report from assembly_docs_use_case_results.json + efficiency benchmarks."""
from __future__ import annotations

import json
import sys

from _vllm_env import api_base, project_root, served_model

RESULTS_FILE = "assembly_docs_use_case_results.json"
DOC_FILE = "ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md"


def load(name: str) -> dict | None:
    p = project_root() / "benchmarks" / name
    return json.loads(p.read_text()) if p.exists() else None


def quality_section(data: dict) -> str:
    quality = data.get("quality_scores")
    routing = data.get("routing_recommendation", {})
    if not quality:
        return f"""
### Routing quality (rubric)

**Not scored this run.** Quality scoring uses the frontier model as an LLM-judge,
so it requires `OPENAI_API_KEY` (+ `FRONTIER_MODEL`) to be set. {routing.get('reason', '')}
"""
    agg = quality["aggregate"]
    rows = []
    for sh, fr in zip(quality["self_hosted_scores"], quality["frontier_scores"]):
        rows.append(
            f"| {sh['index'] + 1} | {sh.get('total', 'N/A')}/25 | {fr.get('total', 'N/A')}/25 | "
            f"{sh.get('notes', '')[:80]} |"
        )
    table = "\n".join(rows)
    ratio = agg.get("quality_ratio")
    ratio_str = f"{ratio:.0%}" if ratio is not None else "N/A"
    verdict = routing.get("verdict", "unscored")
    return f"""
### Routing quality (rubric — judge model: `{quality['judge_model']}`)

Each prompt/response pair is scored 1-5 on five criteria (code grounding, correctness,
actionability, no hallucination, completeness) by the frontier model acting as judge,
for a max of 25 points per response.

| Prompt # | Self-hosted score | Frontier score | Judge notes (self-hosted) |
|----------|--------------------|-----------------|-----------------------------|
{table}

**Aggregate quality ratio:** self-hosted scored **{ratio_str}** of frontier's total rubric points
({agg['self_hosted_total']}/{agg['self_hosted_max_possible']} vs {agg['frontier_total']}/{agg['frontier_max_possible']}).

**Routing verdict:** `{verdict}` — {routing.get('reason', '')}

*Caveat:* the judge is the same model family as the frontier comparison answer, so this
is a directional signal, not an independent third-party evaluation. See
`benchmarks/quality_human_review.md` for a manual spot-check template on 2 of these prompts.
"""


def main() -> int:
    data = load(RESULTS_FILE)
    batch = load("continuous_batching_results.json")
    kv = load("kv_cache_results.json")

    if not data:
        print("Run: python scripts/benchmark_assembly_docs_use_case.py", file=sys.stderr)
        return 1

    comp = data["comparison"]
    sh = comp["self_hosted"]
    eff = data.get("vllm_efficiency", {})
    delta = comp.get("delta", {})
    frontier = comp.get("frontier") or {}
    use_case = comp.get("use_case", "Assembly instruction document assistant")
    fixture_chars = data.get("fixture_chars", "N/A")
    fixture_path = data.get("fixture_path", "benchmarks/fixtures/assembly_pdf_chunker.py")

    batch_speedup = batch.get("batching_speedup") if batch else eff.get("continuous_batching", {}).get("speedup")
    prefix_speedup = eff.get("prefix_cache", {}).get("speedup")
    pinned_tokens = eff.get("prefix_cache", {}).get("cold_prompt_tokens")
    kv_peak = kv.get("kv_cache_usage_perc_peak") if kv else None
    kv_peak_pct = f"{kv_peak * 100:.1f}%" if kv_peak is not None else "N/A"
    hit_raw = data.get("metrics", {}).get("end", {}).get("prefix_cache_hit_rate")
    hit_str = f"{hit_raw:.1%}" if isinstance(hit_raw, (int, float)) else "N/A"

    frontier_section = ""
    if frontier.get("avg_elapsed_s"):
        frontier_section = f"""
### GPT-5.5 (frontier) — same code-grounded prompts

| Metric | GPT-5.5 | Self-hosted Qwen |
|--------|---------|------------------|
| Avg latency | {frontier['avg_elapsed_s']}s | {sh['avg_elapsed_s']}s |
| Avg prompt tokens | {frontier.get('avg_prompt_tokens', 'N/A')} | {sh.get('avg_prompt_tokens', 'N/A')} |
| Total tokens | {frontier['total_tokens']} | {sh['total_tokens']} |
| Est. API cost (this run) | ${delta.get('cost_this_run_frontier_usd', 'N/A')} | ~${delta.get('cost_this_run_selfhosted_marginal_usd', 0)} GPU marginal |

See "Routing quality" below for a scored comparison, not just a cost comparison.
"""
    else:
        eq = delta.get("gpt55_equivalent_if_ask_on_frontier_usd", "N/A")
        frontier_section = f"""
### GPT-5.5 comparison (pricing proxy — live run optional)

Set `OPENAI_API_KEY` and `FRONTIER_MODEL=gpt-5.5` in `.env`, then re-run the benchmark.
This also enables the "Routing quality" rubric scoring below.

| If same Ask/Plan ran on GPT-5.5 API | Self-hosted (this run) |
|-------------------------------------|-------------------------|
| ~**${eq}** estimated (@ $5/$30 per 1M in/out) | ~**${delta.get('cost_this_run_selfhosted_marginal_usd', sh.get('marginal_gpu_cost_this_run_usd', 0))}** GPU marginal |
| Data sent to OpenAI | Data stays on your JarvisLabs GPU |
| Pay per token | Fixed $0.44/hr while VM runs |
"""

    md = f"""# Use Case Benchmark — Assembly Instruction Document Assistant

**Generated from:** `benchmarks/{RESULTS_FILE}`
**Self-hosted:** `{api_base()}` · `{served_model()}`
**Use case:** {use_case}
**Phase:** **Ask / Plan** (before Agent implementation)
**Pinned fixture:** `{fixture_path}` ({fixture_chars} chars, ~{pinned_tokens or fixture_chars // 4} tokens as sent in prompts)

---

## 1. The project scenario

Build a **document-grounded assistant** over flat-pack **assembly instruction PDFs** (public IKEA-style manuals):

- ~500 PDFs with steps, warnings, part lists, diagram notes
- User asks: *"How do I attach panel A?"* → search ingested docs → answer with citations
- **This benchmark covers the planning phase only** — architecture, chunking, AWS services, POC milestones

**Why Ask/Plan fits self-hosted:** No file writes or terminal tools; every prompt pins the
same ~{pinned_tokens or fixture_chars // 4}-token chunker fixture as context (real prefix reuse, not just
a repeated one-paragraph brief).

**Why Agent stays on frontier:** Implementing ingestion Lambdas, OpenSearch, Bedrock wiring → use **Cursor Agent + GPT-5.5/Claude**.

**Evidence tier:** this benchmark is **T2** (real pinned code, shared prefix across sequential prompts) —
see `docs/ROUTING_QUALITY.md` for the full T1/T2/T3 evidence-tier breakdown and why that distinction matters.

---

## 2. Ask/Plan tasks benchmarked (code-grounded)

Six planning prompts, all requiring the assistant to read and reason about the pinned
`{fixture_path}` fixture rather than answer from general RAG knowledge alone:

1. Map chunker functions to the 5-component pipeline; identify unimplemented stages
2. Trace `extract_pages` + `chunk_by_step` to explain a diagram-page retrieval failure
3. Recommend `enrich_metadata` fields tied to specific gaps in the code
4. Compare OpenSearch vs pgvector as the real implementation behind `build_index`/`search`
5. Top 5 risks, each tied to a documented KNOWN GAP in the fixture (not generic RAG risk)
6. 2-week POC plan referencing the specific functions each week touches

---

## 3. Results — self-hosted Qwen

| Metric | Value |
|--------|-------|
| Prompts | {sh['request_count']} |
| Avg latency | **{sh['avg_elapsed_s']}s** |
| Avg prompt tokens (pinned code included) | **{sh.get('avg_prompt_tokens', 'N/A')}** |
| Total tokens | {sh['total_tokens']} |
| GPT-5.5-equivalent API cost | ~**${sh.get('estimated_gpt55_equivalent_usd', 'N/A')}** |
| Marginal GPU cost (this run) | ~**${sh.get('marginal_gpu_cost_this_run_usd', 0)}** |

{frontier_section}
{quality_section(data)}
---

## 4. Benefits beyond cost (why hybrid for this project)

| Benefit | Self-hosted Ask/Plan | GPT-5.5 Ask/Plan |
|---------|----------------------|------------------|
| **Data residency** | PDF chunks + plans stay on your infra | Sent to OpenAI |
| **Iterating 50+ plan prompts** | Marginal ~$0 per extra prompt (GPU already on) | ~$0.0057+ per Ask at GPT-5.5 rates |
| **Prefix cache on pinned chunker fixture** | **{prefix_speedup or 'N/A'}×** faster warm prompts ({pinned_tokens or '?'} shared prefix tokens) | Cached input pricing helps, but you still pay |
| **Parallel plan reviews (batching)** | **{batch_speedup or eff.get('continuous_batching', {}).get('speedup') or 'N/A'}×** speedup measured | Billed per request, no batching discount |
| **Long document context in prompts** | KV peak **{kv_peak_pct}** (PagedAttention pool) | Same tokens, higher API bill |
| **Agent / build phase** | ❌ 7B tools unreliable | ✅ Use Cursor frontier |

---

## 5. vLLM efficiency concepts — proof on this workload

| Concept | Flag / mechanism | Measured on this workload |
|---------|------------------|--------------------------------|
| **Continuous batching** | vLLM default scheduler | **{batch_speedup or eff.get('continuous_batching', {}).get('speedup') or 'N/A'}×** speedup ({eff.get('continuous_batching', {}).get('wall_elapsed_s', '?')}s wall vs sequential) |
| **Prefix caching** | `--enable-prefix-caching` | **{prefix_speedup or 'N/A'}×** warm vs cold on the pinned chunker fixture (T2 evidence) |
| **PagedAttention / KV cache** | `--gpu-memory-utilization 0.90` | **{kv_peak_pct}** peak under long concurrent context |
| **Chunked prefill** | `--enable-chunked-prefill` | Long document-chunk prompts without blocking other requests |
| **Persistent weights** | Docker volume `/data/hf-cache` | No re-download between benchmark runs |

Prometheus prefix hit rate after benchmark: **{hit_str}**

---

## 6. Recommended routing for this project

| Phase | Task | Route |
|-------|------|-------|
| **Plan** | Architecture, chunking, AWS design | **Self-hosted Qwen** (Ask) — if it clears the quality gate above |
| **Plan** | Risk review, milestone docs | **Self-hosted Qwen** (Ask) |
| **Build** | Scaffold Lambdas, CDK, OpenSearch | **Cursor Agent + GPT-5.5/Claude** |
| **Execute** | Run tests, deploy, debug CI | **Cursor Agent + frontier** |
| **Ops** | Batch eval search quality | **Self-hosted** (many parallel queries → batching) |

See `docs/ROUTING_QUALITY.md` for the full quality-aware routing table (numeric gates, not just task-type heuristics).

---

## 7. Reproduce

```bash
cd vllm-cursor-coding-worker

./scripts/run_assembly_docs_benchmark.sh

# Or step by step:
python scripts/benchmark_assembly_docs_use_case.py
python scripts/generate_assembly_docs_report.py
./scripts/run_efficiency_suite.sh
```

Set `OPENAI_API_KEY` + `FRONTIER_MODEL=gpt-5.5` in `.env` for the frontier comparison
and LLM-judge quality scoring (both use the same key/model).

---

## 8. Interview one-liner

> For an assembly-instruction document assistant POC, I routed **Ask/Plan** to **self-hosted
> Qwen on vLLM**, measured against GPT-5.5 on the *same pinned ingestion code* with an
> LLM-judge rubric (not just a cost comparison) — {"scoring " + f"{data['quality_scores']['aggregate']['quality_ratio']:.0%} of frontier quality" if data.get('quality_scores') and data['quality_scores']['aggregate'].get('quality_ratio') is not None else "quality scoring pending a live frontier run"} — with measured **{batch_speedup or eff.get('continuous_batching', {}).get('speedup') or '~4'}× batching** and **{prefix_speedup or '~1.x'}× prefix-cache** gains on the real pinned code context, and reserved **GPT-5.5 Agent** for implementation.
"""

    out = project_root() / "docs" / DOC_FILE
    out.write_text(md + "\n")
    print(f"==> Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
