# Use Case Benchmark — Test-Plan Session (Pinned Function)

**Generated from:** `benchmarks/test_plan_use_case_results.json`
**Self-hosted:** `http://217.18.55.130:6006` · `qwen-coder-7b`
**Pinned fixture:** `benchmarks/fixtures/work_order_allocator.py` (3601 chars) — function `allocate_work_order`
**Session type:** multi-turn Ask session, same pinned function referenced across all 10 turns

---

## 1. Why this benchmark exists

The assembly-docs benchmark (`docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md`) grounds prompts in
pinned code, but each of its 6 prompts is still an independent question. This benchmark adds
the case reviewer feedback said was missing from the routing thesis:

- **Same function pinned across many prompts** (explain -> edge cases -> mocks -> generate
  tests -> find gaps -> add tests -> consolidate), so later turns depend on earlier ones —
  real prefix + conversation-history reuse, not independent Q&A.
- **Output scored objectively** (line/branch coverage from `pytest --cov`), not just "both
  produced reasonable prose."
- **Isolates reasoning from scale**: since both backends see identical pinned code and an
  identical prompt sequence, a coverage gap reflects code-reasoning quality, not context size.

Evidence tier: **T2/T3** — see `docs/ROUTING_QUALITY.md` for the full tier breakdown.

---

## 2. The 10-turn session

1. Explain what `allocate_work_order` does, in plain language, covering all 5 documented rules.
2. List every input edge case you can find (empty lists, boundary conditions, mixed severities, non-OPEN statuses). Be exhaustive.
3. Which single branch in this function carries the highest business risk if it has a bug, and why?
4. What pytest fixtures or mock objects (if any) would you set up before writing tests for this function?
5. Generate a complete `test_work_order_allocator.py` pytest file covering the rules and edge cases you identified so far.
6. Looking back at the tests you just wrote, which of the branches or edge cases from turn 2 are still NOT covered?
7. Add tests for the duplicate-suppression branch (rule 2) and the closed/escalated-orders-are-ignored behavior, if not already covered.
8. Add tests for the at-capacity rejection branch (rule 4), including the P1-override case described in the docstring. If you believe the P1-override case is unreachable given the function's actual branch order, say so explicitly instead of writing a test that can't pass.
9. Consolidate everything into one final, complete `test_work_order_allocator.py` file that supersedes all earlier versions. This is the version that will be graded for coverage.
10. In one paragraph, summarize your overall test strategy and its known gaps.

---

## 3. Session results

| Metric | Self-hosted | Frontier |
|--------|-------------|----------|
| Turns | 10 | 10 |
| Avg latency/turn | 42.666s | 33.594s |
| Total tokens | 51061 | 93015 |
| Turn 1 prompt tokens | 1028 | 1033 |
| Turn 10 prompt tokens | 8555 | 17652 |


### Coverage results (objective — `pytest --cov`)

| Backend | Line coverage | Branch coverage | Tests passed | pytest result |
|---------|---------------|------------------|---------------|-----------------|
| Self-hosted (qwen-coder-7b) | 89.2% | 83.3% | 3/16 (19%) | exit=1 |
| Frontier (gpt-5.5) | 100.0% | 100.0% | 58/58 (100%) | exit=0 |

**Coverage ratio (self-hosted / frontier):** **89%**

**Routing verdict:** `route_to_frontier` — Self-hosted reached 89% line coverage (clears the 80% coverage gate), but only 19% of its own generated tests actually pass (below the 80% pass-rate gate) -- coverage.py counts a line as covered even when the test that touches it fails or errors, so coverage % alone overstates this suite's quality.

**Why both gates matter:** `pytest --cov` marks a line "covered" the instant it executes, even inside
a test that then fails an assertion or raises an unhandled error. A generated suite can therefore reach
high line coverage while being mostly broken -- so this benchmark requires self-hosted to *also* clear
a 80% pass-rate gate on its own tests, not just touch the same lines frontier's
tests touch.

Golden branch checklist for this fixture (including the intentionally unreachable
"P1 override at capacity" branch documented in the docstring) is in
`benchmarks/fixtures/golden/test_plan_branches.json`.


### Rubric spot-check (test-generation / gap-filling / consolidation turns)

| Turn # | Self-hosted score | Frontier score |
|--------|--------------------|-----------------|
| 5 | 11/25 | 23/25 |
| 7 | 6/25 | 25/25 |
| 9 | 12/25 | 25/25 |

**Aggregate rubric ratio:** 40% (secondary signal — coverage % above is the primary metric).

---

## 4. Prefix / session-growth notes

- Turn 1 prompt tokens: **1028** (pinned fixture + first question)
- Turn 10 prompt tokens: **8555** (pinned fixture + full 9-turn history)
- prompt_tokens growing across turns reflects the accumulating pinned-code + conversation-history prefix that Cursor Ask sessions exhibit; latency here includes generation time so it is not a pure prefix-cache speedup signal on its own (see docs/ROUTING_QUALITY.md evidence tiers).

This growing-prefix pattern is what the reviewer meant by "context doesn't grow with session
volume" in the original assembly-docs critique — this benchmark's prompt tokens *do* grow
turn over turn, unlike six independent architecture questions.

---

## 5. Reproduce

```bash
cd vllm-cursor-coding-worker
./scripts/run_test_plan_benchmark.sh

# Or step by step:
python scripts/benchmark_test_plan_use_case.py
python scripts/score_test_plan_coverage.py
python scripts/generate_test_plan_report.py
```

Set `OPENAI_API_KEY` + `FRONTIER_MODEL=gpt-5.5` in `.env` for the frontier session,
coverage comparison, and rubric spot-check.

---

## 6. Interview one-liner

> On a pinned work-order-allocation function, I ran the same 10-turn test-plan session
> (explain, edge cases, generate tests, find gaps, consolidate) against self-hosted Qwen
> and GPT-5.5, then scored the generated pytest suites with `pytest --cov` instead of
> eyeballing them — isolating whether the routing-quality gap is real reasoning ability
> or just model scale, on the exact repeated-context pattern Cursor Ask sessions produce.

