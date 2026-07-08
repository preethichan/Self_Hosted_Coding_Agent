# Benchmarks

## Phase 2 — serving efficiency

Run from project root after Phase 1 is healthy:

```bash
./scripts/run-phase2.sh
# or the fuller suite:
./scripts/run_efficiency_suite.sh
```

Outputs:

| File | Produced by |
|------|-------------|
| `metrics_snapshot.json` | `scrape_metrics.py` |
| `continuous_batching_results.json` | `benchmark_continuous_batching.py` |
| `prefix_caching_results.json` | `benchmark_prefix_caching.py` (T1 evidence tier — synthetic shared prefix) |
| `kv_cache_results.json` | `benchmark_kv_cache.py` |
| `ask_workload_results.json` | `benchmark_ask_workload.py` |
| `cost_analysis.json`, `efficiency_report.json` | `generate_efficiency_report.py` |

See `docs/serving-efficiency.md` for interpretation and Cursor impact (benchmarks add brief load only while running).

## Phase 3 — routing quality

Run from project root once Phase 2 is healthy (`OPENAI_API_KEY` recommended for full scoring):

```bash
./scripts/run_routing_quality_suite.sh
```

Outputs:

| File | Produced by |
|------|-------------|
| `fixtures/assembly_pdf_chunker.py`, `fixtures/work_order_allocator.py`, `fixtures/golden/test_plan_branches.json` | Pinned code fixtures the benchmarks below are grounded in (not generated — hand-authored, checked in) |
| `assembly_docs_use_case_results.json` | `benchmark_assembly_docs_use_case.py` — code-grounded Ask/Plan on pinned chunker fixture; includes `quality_scores` (LLM-judge rubric) and `routing_recommendation`. T2 evidence tier. |
| `test_plan_use_case_results.json` | `benchmark_test_plan_use_case.py` (session) → `score_test_plan_coverage.py` (adds `coverage`) — multi-turn session on one pinned function, scored with `pytest --cov`. T2/T3 evidence tier. |
| `quality_human_review.md` | `generate_quality_human_review.py` — manual spot-check template (2 prompts per benchmark) |

See `docs/ROUTING_QUALITY.md` for the routing table these numbers feed into, and the
T1/T2/T3 prefix-cache evidence-tier definitions.
