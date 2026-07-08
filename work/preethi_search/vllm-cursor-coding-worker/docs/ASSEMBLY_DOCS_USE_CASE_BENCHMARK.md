# Use Case Benchmark — Assembly Instruction Document Assistant

**Generated from:** `benchmarks/assembly_docs_use_case_results.json`
**Self-hosted:** `http://217.18.55.130:6006` · `qwen-coder-7b`
**Use case:** Assembly instruction document assistant (flat-pack manuals, IKEA-style)
**Phase:** **Ask / Plan** (before Agent implementation)
**Pinned fixture:** `benchmarks/fixtures/assembly_pdf_chunker.py` (5786 chars, ~1687 tokens as sent in prompts)

---

## 1. The project scenario

Build a **document-grounded assistant** over flat-pack **assembly instruction PDFs** (public IKEA-style manuals):

- ~500 PDFs with steps, warnings, part lists, diagram notes
- User asks: *"How do I attach panel A?"* → search ingested docs → answer with citations
- **This benchmark covers the planning phase only** — architecture, chunking, AWS services, POC milestones

**Why Ask/Plan fits self-hosted:** No file writes or terminal tools; every prompt pins the
same ~1687-token chunker fixture as context (real prefix reuse, not just
a repeated one-paragraph brief).

**Why Agent stays on frontier:** Implementing ingestion Lambdas, OpenSearch, Bedrock wiring → use **Cursor Agent + GPT-5.5/Claude**.

**Evidence tier:** this benchmark is **T2** (real pinned code, shared prefix across sequential prompts) —
see `docs/ROUTING_QUALITY.md` for the full T1/T2/T3 evidence-tier breakdown and why that distinction matters.

---

## 2. Ask/Plan tasks benchmarked (code-grounded)

Six planning prompts, all requiring the assistant to read and reason about the pinned
`benchmarks/fixtures/assembly_pdf_chunker.py` fixture rather than answer from general RAG knowledge alone:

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
| Prompts | 6 |
| Avg latency | **23.942s** |
| Avg prompt tokens (pinned code included) | **1715.3** |
| Total tokens | 12770 |
| GPT-5.5-equivalent API cost | ~**$0.1258** |
| Marginal GPU cost (this run) | ~**$0.0176** |


### GPT-5.5 (frontier) — same code-grounded prompts

| Metric | GPT-5.5 | Self-hosted Qwen |
|--------|---------|------------------|
| Avg latency | 24.737s | 23.942s |
| Avg prompt tokens | 1709.8 | 1715.3 |
| Total tokens | 18078 | 12770 |
| Est. API cost (this run) | $0.2859 | ~$0.0176 GPU marginal |

See "Routing quality" below for a scored comparison, not just a cost comparison.


### Routing quality (rubric — judge model: `gpt-5.5`)

Each prompt/response pair is scored 1-5 on five criteria (code grounding, correctness,
actionability, no hallucination, completeness) by the frontier model acting as judge,
for a max of 25 points per response.

| Prompt # | Self-hosted score | Frontier score | Judge notes (self-hosted) |
|----------|--------------------|-----------------|-----------------------------|
| 1 | 17/25 | 23/25 | The response cites the relevant functions but incorrectly treats retrieve as hav |
| 2 | 18/25 | 23/25 | The response correctly grounds the main failure in `extract_pages` not OCRing `h |
| 3 | 16/25 | 24/25 | The response is grounded in `enrich_metadata` and related patterns, but it only  |
| 4 | 10/25 | 24/25 | The response gives a generic vector-store comparison but barely ties recommendat |
| 5 | 19/25 | 22/25 | The response is mostly grounded in the named functions and documented gaps, but  |
| 6 | 19/25 | 23/25 | The response references the relevant functions and known gaps, but its warning l |

**Aggregate quality ratio:** self-hosted scored **71%** of frontier's total rubric points
(99/150 vs 139/150).

**Routing verdict:** `route_to_frontier` — Self-hosted scored 71% of frontier on the code-grounded rubric, below the 85% gate for routing this task class to self-hosted Ask.

*Caveat:* the judge is the same model family as the frontier comparison answer, so this
is a directional signal, not an independent third-party evaluation. See
`benchmarks/quality_human_review.md` for a manual spot-check template on 2 of these prompts.

---

## 4. Benefits beyond cost (why hybrid for this project)

| Benefit | Self-hosted Ask/Plan | GPT-5.5 Ask/Plan |
|---------|----------------------|------------------|
| **Data residency** | PDF chunks + plans stay on your infra | Sent to OpenAI |
| **Iterating 50+ plan prompts** | Marginal ~$0 per extra prompt (GPU already on) | ~$0.0057+ per Ask at GPT-5.5 rates |
| **Prefix cache on pinned chunker fixture** | **1.21×** faster warm prompts (1687 shared prefix tokens) | Cached input pricing helps, but you still pay |
| **Parallel plan reviews (batching)** | **4.67×** speedup measured | Billed per request, no batching discount |
| **Long document context in prompts** | KV peak **11.6%** (PagedAttention pool) | Same tokens, higher API bill |
| **Agent / build phase** | ❌ 7B tools unreliable | ✅ Use Cursor frontier |

---

## 5. vLLM efficiency concepts — proof on this workload

| Concept | Flag / mechanism | Measured on this workload |
|---------|------------------|--------------------------------|
| **Continuous batching** | vLLM default scheduler | **4.67×** speedup (8.048s wall vs sequential) |
| **Prefix caching** | `--enable-prefix-caching` | **1.21×** warm vs cold on the pinned chunker fixture (T2 evidence) |
| **PagedAttention / KV cache** | `--gpu-memory-utilization 0.90` | **11.6%** peak under long concurrent context |
| **Chunked prefill** | `--enable-chunked-prefill` | Long document-chunk prompts without blocking other requests |
| **Persistent weights** | Docker volume `/data/hf-cache` | No re-download between benchmark runs |

Prometheus prefix hit rate after benchmark: **97.4%**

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
> LLM-judge rubric (not just a cost comparison) — scoring 71% of frontier quality — with measured **4.67× batching** and **1.21× prefix-cache** gains on the real pinned code context, and reserved **GPT-5.5 Agent** for implementation.

