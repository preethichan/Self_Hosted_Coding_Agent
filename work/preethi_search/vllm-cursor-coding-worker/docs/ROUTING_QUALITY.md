# Routing Quality — Beyond Cost

**Companion to:** `docs/EFFICIENCY_AND_ROUTING_STORY.md` (serving efficiency proof) and
`docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md` (narrative writeup — Part 2 of 2; Part 1 covers
deployment and inference parameters in `docs/MEDIUM_POST_PART1_DEPLOYMENT.md`).

## Why this doc exists

Early versions of this project's routing story implied self-hosted Qwen was "good enough"
for Ask/Plan based on one benchmark (assembly-docs architecture planning) that:

- used independent, single-shot architecture questions (no session or code-reading required)
- measured prefix caching on a ~300-token shared brief, not real pinned `@`-file context
- never scored response *quality* against a frontier model — only cost and latency

A reviewer correctly pushed back: that benchmark proves serving efficiency and hybrid
economics, but not that self-hosted 7B is a quality-safe routing target for code-grounded
Ask work. This doc separates the two proofs and defines the numeric gates this project
actually uses to route.

```mermaid
flowchart TB
  subgraph proofA [Proof A: Serving efficiency — vLLM works]
    batch[Continuous batching]
    prefixT1[Prefix caching - synthetic prefix]
    kv[KV cache / PagedAttention]
  end
  subgraph proofB [Proof B: Routing quality — 7B is good enough for X]
    assembly["Assembly-docs benchmark<br/>pinned chunker + rubric judge"]
    testplan["Test-plan benchmark<br/>pinned function + pytest coverage"]
  end
  proofA -->|"vLLM techniques work"| verdict[Routing decision]
  proofB -->|"quality gate met or not"| verdict
```

---

## 1. The quality-aware routing table

Replace the earlier implicit "Ask = self-hosted, Agent = frontier" table with numeric gates
backed by the two benchmarks below.

| Route to **self-hosted 7B** | Route to **frontier** |
|------------------------------|--------------------------|
| No tools needed (pure Ask/Plan chat) | Agent / terminal / multi-file edits (7B tool-calling is unreliable — verified separately) |
| Rubric score ≥ **85%** of frontier on the code-grounded Ask benchmark (`docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md`) | Below the 85% rubric gate for that task class |
| Line coverage ≥ **80%** of frontier **and** self-hosted's own tests pass ≥ **80%** of the time on the test-plan benchmark (`docs/TEST_PLAN_USE_CASE_BENCHMARK.md`) — both gates required, since coverage alone counts lines touched by failing/erroring tests | Below either the 80% coverage gate or the 80% self-hosted pass-rate gate |
| GPU already on, or Ask volume exceeds the ~232 requests/day break-even (`docs/EFFICIENCY_AND_ROUTING_STORY.md`) | One-off, high-stakes architecture sign-off where quality > cost |
| Sensitive planning/code context must stay on your infra | — |

**Measured values (live run, judge/frontier model `gpt-5.5`):**

| Benchmark | Metric | Self-hosted | Frontier | Ratio | Gate | Verdict |
|-----------|--------|-------------|----------|-------|------|---------|
| Assembly-docs (code-grounded) | LLM-judge rubric (25 pts/response, 6 prompts) | 99/150 | 139/150 | **71%** | ≥85% | `route_to_frontier` |
| Test-plan (pinned function) | pytest line coverage | 89.2% (3/16 tests passing, 19%) | 100.0% (58/58 passing) | **89%** coverage, **19%** self-hosted pass-rate | ≥80% coverage **and** ≥80% self-hosted pass-rate | `route_to_frontier` |

**Reading the test-plan result:** self-hosted's generated suite reached 89% *line* coverage but
only 3 of its 16 tests actually pass (6 fail, 7 error) — `pytest --cov` marks a line "covered" the
instant it executes, even inside a test that then throws. Coverage % alone would have wrongly
suggested `route_to_self_hosted` at the 80% gate; the pass-rate gate (added after seeing this
exact failure mode) catches it. This is also consistent with the rubric spot-check on the same
session (self-hosted 40% of frontier's points on the test-generation/gap-filling/consolidation
turns) — two independent signals agreeing that self-hosted underperforms on this task class.

**Net result of this run: self-hosted Qwen 2.5-Coder-7B did not clear the quality gate on either
benchmarked task class against GPT-5.5.** This project's routing thesis is about the *methodology*
(gate Ask/Plan routing on measured quality, not vibes) more than a specific "7B is good enough"
verdict — with these two benchmarks, the honest conclusion for this model pair is: keep Ask/Plan on
frontier for code-grounded work too, and self-hosted's case rests on cost/data-residency/batching
economics (`docs/EFFICIENCY_AND_ROUTING_STORY.md`), not measured quality parity. A larger or
better-tuned self-hosted model could clear these same gates — re-run `./scripts/run_routing_quality_suite.sh`
against it and compare.

These values are stored in `benchmarks/assembly_docs_use_case_results.json` (`routing_recommendation`)
and `benchmarks/test_plan_use_case_results.json` (`coverage.coverage_ratio`, `coverage.self_hosted.pass_rate`).
Re-run `./scripts/run_routing_quality_suite.sh` with `OPENAI_API_KEY` set to regenerate — see section 4.

**Important:** these gates are per task-class, not universal. A 7B model clearing the gate on
"explain this pinned chunker" says nothing about whether it clears the gate on, say, "design a
multi-region failover strategy." Re-run the relevant benchmark before extending the routing
table to a new task type.

---

## 2. Why two benchmarks, not one

| | Assembly-docs (Option B) | Test-plan (pinned function) |
|---|---|---|
| **Context shape** | Same ~1.4K-token pinned chunker fixture resent every prompt; 6 independent code-grounded questions | Same pinned function; conversation history accumulates across 10 sequential turns |
| **What it isolates** | Whether a model can reason about *this specific* pinned code instead of giving generic RAG advice | Whether a model's follow-up answers build on earlier turns the way a real Cursor Ask session does |
| **Scoring** | LLM-judge rubric (5 criteria, 1-5 each, judged by the frontier model) | Objective: `pytest --cov` line/branch coverage on the generated test suite |
| **Reviewer critique addressed** | "No deep code-reading, no quality delta to measure" | "No repeated context across many prompts," "context doesn't grow with session volume" |
| **Weakness** | Judge is the same model family as the frontier answer being judged (documented, not independent) | Coverage measures test *thoroughness*, not whether the model's prose explanations are correct |

Neither benchmark alone is sufficient; together they cover reasoning quality (rubric) and
objectively verifiable output (coverage) on two different repeated-context shapes (static
pinned prefix vs. growing conversation history).

---

## 3. Prefix-cache evidence tiers

Not every "prefix caching helps" claim in this project rests on the same evidence. Use this
table to match the claim in any doc to what was actually measured.

| Tier | Source | What it proves | How to cite it |
|------|--------|-----------------|------------------|
| **T1 — Measured (synthetic)** | `scripts/benchmark_prefix_caching.py` — ~2K-token repeated synthetic system block, 2 follow-up prompts | Prefix caching mechanism works and produces a measurable speedup in this vLLM deployment | "1.15–1.3× warm vs cold (microbenchmark, synthetic prefix)" |
| **T2 — Measured (real pinned code)** | `scripts/benchmark_assembly_docs_use_case.py` (`run_vllm_efficiency_extras`) — real ~1.4K-token chunker fixture resent across 6 code-grounded prompts; `scripts/benchmark_test_plan_use_case.py` — growing conversation history across 10 turns on one pinned function | Prefix reuse on realistic pinned-file-sized context, and prompt-token growth across a real multi-turn session | "1.X× on the pinned chunker fixture (T2)"; "prompt tokens grew from N to M across a 10-turn session (T2/T3)" |
| **T3 — Extrapolated, not measured** | N/A — no benchmark in this repo | Full Cursor session with multiple `@`-mentioned files, project rules, and 10-20KB+ of combined context | "Expected to benefit further; not measured in this POC" — never state a number here |

**Rule for every doc in this project:** if a sentence claims a prefix-cache benefit, it must
cite a tier. Do not describe a T1 (synthetic, small) measurement using language that implies
T2/T3 fidelity (e.g. "mimicking a real design sprint where context repeats" — that phrase
was removed from `docs/MEDIUM_POST.md` because the underlying benchmark at the time was T1,
not T2).

---

## 4. How to (re)generate the numbers in this doc

```bash
cd vllm-cursor-coding-worker
cp .env.example .env   # if not already done
# set OPENAI_API_KEY and FRONTIER_MODEL=gpt-5.5 in .env for full scoring

./scripts/run_routing_quality_suite.sh
```

This runs, in order:

1. `benchmark_assembly_docs_use_case.py` → `generate_assembly_docs_report.py` — writes
   `benchmarks/assembly_docs_use_case_results.json` (includes `quality_scores` and
   `routing_recommendation`) and `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md`.
2. `benchmark_test_plan_use_case.py` → `score_test_plan_coverage.py` →
   `generate_test_plan_report.py` — writes `benchmarks/test_plan_use_case_results.json`
   (includes `coverage` and `quality_scores`) and `docs/TEST_PLAN_USE_CASE_BENCHMARK.md`.
3. `generate_quality_human_review.py` — writes `benchmarks/quality_human_review.md`,
   a manual spot-check template pulling 2 real prompt/response pairs from each benchmark.

Without `OPENAI_API_KEY`, both benchmarks still run against the self-hosted endpoint and
report cost/latency, but `routing_recommendation` and `coverage_ratio` will read `"unscored"`
— the quality claims in section 1 require the live frontier + judge run.

For a manual sanity check beyond the automated rubric/coverage numbers, see
`benchmarks/quality_human_review.md` (generated template) for a side-by-side spot-check on
a couple of prompts per benchmark.

---

## 5. What this does and does not prove

**Proves:**
- Whether self-hosted Qwen clears a defined quality bar on *these two specific task
  classes* (code-grounded planning Q&A; test generation on a pinned function), relative
  to one frontier model at one point in time.
- That prefix-cache and batching gains hold up on realistic pinned-code-sized context (T2),
  not just synthetic microbenchmarks (T1).

**Does not prove:**
- General "7B is as good as frontier for Ask" — the routing table's gates are scoped to the
  benchmarked task classes and must be re-validated for new ones.
- Independent quality judgment — the LLM-judge is the same model family as the frontier
  answer it grades; the coverage metric is objective but only measures test *breadth*, not
  correctness of prose explanations.
- Anything about Agent/Execute quality — tool-calling reliability is verified separately
  and is out of scope for this doc.
