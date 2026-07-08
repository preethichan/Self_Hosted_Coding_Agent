#!/usr/bin/env python3
"""Generate markdown report from test_plan_use_case_results.json."""
from __future__ import annotations

import json
import sys

from _vllm_env import api_base, project_root, served_model

RESULTS_FILE = "test_plan_use_case_results.json"
DOC_FILE = "TEST_PLAN_USE_CASE_BENCHMARK.md"
# Quality gates used in docs/ROUTING_QUALITY.md -- keep in sync. Coverage alone
# is gameable: coverage.py counts a line as "covered" the instant it executes,
# even inside a test that then fails an assertion or errors out. A suite that
# touches every line but mostly fails/errors is not a suite you'd trust in a
# routing decision, so self-hosted must also pass most of its own tests.
COVERAGE_ROUTING_THRESHOLD = 0.80
SELF_HOSTED_PASS_RATE_GATE = 0.80


def load(name: str) -> dict | None:
    p = project_root() / "benchmarks" / name
    return json.loads(p.read_text()) if p.exists() else None


def coverage_section(data: dict) -> str:
    coverage = data.get("coverage")
    if not coverage:
        return (
            "\n### Coverage results\n\n**Not scored yet.** Run "
            "`python scripts/score_test_plan_coverage.py` after the benchmark to fill this in.\n"
        )

    sh = coverage.get("self_hosted", {})
    fr = coverage.get("frontier", {})
    ratio = coverage.get("coverage_ratio")
    ratio_str = f"{ratio:.0%}" if ratio is not None else "N/A"
    sh_pass_rate = sh.get("pass_rate")

    verdict = "unscored"
    reason = "Coverage ratio requires both self-hosted and frontier runs with extractable pytest code."
    if ratio is not None:
        coverage_ok = ratio >= COVERAGE_ROUTING_THRESHOLD
        pass_rate_ok = sh_pass_rate is not None and sh_pass_rate >= SELF_HOSTED_PASS_RATE_GATE
        passes = coverage_ok and pass_rate_ok
        verdict = "route_to_self_hosted" if passes else "route_to_frontier"
        if not coverage_ok:
            reason = (
                f"Self-hosted reached {ratio:.0%} of frontier's line coverage, "
                f"below the {COVERAGE_ROUTING_THRESHOLD:.0%} gate."
            )
        elif not pass_rate_ok:
            pass_rate_str = f"{sh_pass_rate:.0%}" if sh_pass_rate is not None else "N/A"
            reason = (
                f"Self-hosted reached {ratio:.0%} line coverage (clears the {COVERAGE_ROUTING_THRESHOLD:.0%} "
                f"coverage gate), but only {pass_rate_str} of its own generated tests actually pass "
                f"(below the {SELF_HOSTED_PASS_RATE_GATE:.0%} pass-rate gate) -- coverage.py counts a line "
                "as covered even when the test that touches it fails or errors, so coverage % alone "
                "overstates this suite's quality."
            )
        else:
            reason = (
                f"Self-hosted reached {ratio:.0%} of frontier's line coverage and "
                f"{sh_pass_rate:.0%} of its own tests pass -- both gates met."
            )

    def row(label: str, d: dict) -> str:
        if "error" in d:
            return f"| {label} | error: {d['error']} | - | - | - |"
        total = d.get("num_tests_total")
        pass_rate = d.get("pass_rate")
        pass_str = (
            f"{d.get('num_passed', 0)}/{total} ({pass_rate:.0%})" if total and pass_rate is not None else "N/A"
        )
        return (
            f"| {label} | {d.get('line_coverage_pct', 'N/A')}% | "
            f"{d.get('branch_coverage_pct', 'N/A')}% | {pass_str} | exit={d.get('pytest_exit_code', 'N/A')} |"
        )

    return f"""
### Coverage results (objective — `pytest --cov`)

| Backend | Line coverage | Branch coverage | Tests passed | pytest result |
|---------|---------------|------------------|---------------|-----------------|
{row('Self-hosted (' + data.get('model_self_hosted', '7B') + ')', sh)}
{row('Frontier (' + (data.get('model_frontier') or 'frontier') + ')', fr)}

**Coverage ratio (self-hosted / frontier):** **{ratio_str}**

**Routing verdict:** `{verdict}` — {reason}

**Why both gates matter:** `pytest --cov` marks a line "covered" the instant it executes, even inside
a test that then fails an assertion or raises an unhandled error. A generated suite can therefore reach
high line coverage while being mostly broken -- so this benchmark requires self-hosted to *also* clear
a {SELF_HOSTED_PASS_RATE_GATE:.0%} pass-rate gate on its own tests, not just touch the same lines frontier's
tests touch.

Golden branch checklist for this fixture (including the intentionally unreachable
"P1 override at capacity" branch documented in the docstring) is in
`benchmarks/fixtures/golden/test_plan_branches.json`.
"""


def quality_section(data: dict) -> str:
    quality = data.get("quality_scores")
    if not quality:
        return (
            "\n### Rubric spot-check (turns 5, 7, 9)\n\n**Not scored this run** — requires "
            "`OPENAI_API_KEY` set so the frontier model can act as judge.\n"
        )
    agg = quality["aggregate"]
    ratio = agg.get("quality_ratio")
    ratio_str = f"{ratio:.0%}" if ratio is not None else "N/A"
    rows = []
    for sh, fr in zip(quality["self_hosted_scores"], quality["frontier_scores"]):
        rows.append(f"| {sh['index'] + 1} | {sh.get('total', 'N/A')}/25 | {fr.get('total', 'N/A')}/25 |")
    table = "\n".join(rows)
    return f"""
### Rubric spot-check (test-generation / gap-filling / consolidation turns)

| Turn # | Self-hosted score | Frontier score |
|--------|--------------------|-----------------|
{table}

**Aggregate rubric ratio:** {ratio_str} (secondary signal — coverage % above is the primary metric).
"""


def main() -> int:
    data = load(RESULTS_FILE)
    if not data:
        print("Run: python scripts/benchmark_test_plan_use_case.py", file=sys.stderr)
        return 1

    sh = data.get("self_hosted", {})
    fr = data.get("frontier") or {}
    fixture_chars = data.get("fixture_chars", "N/A")
    fixture_path = data.get("fixture_path", "benchmarks/fixtures/work_order_allocator.py")
    growth = sh.get("prefix_growth", {})

    frontier_run = fr.get("avg_elapsed_s") is not None
    frontier_table = ""
    if frontier_run:
        frontier_table = f"""
| Metric | Self-hosted | Frontier |
|--------|-------------|----------|
| Turns | {sh.get('turn_count')} | {fr.get('turn_count')} |
| Avg latency/turn | {sh.get('avg_elapsed_s')}s | {fr.get('avg_elapsed_s')}s |
| Total tokens | {sh.get('total_tokens')} | {fr.get('total_tokens')} |
| Turn 1 prompt tokens | {growth.get('turn1_prompt_tokens', 'N/A')} | {fr.get('prefix_growth', {}).get('turn1_prompt_tokens', 'N/A')} |
| Turn 10 prompt tokens | {growth.get('turn10_prompt_tokens', 'N/A')} | {fr.get('prefix_growth', {}).get('turn10_prompt_tokens', 'N/A')} |
"""
    else:
        frontier_table = (
            "\nFrontier comparison skipped — set `OPENAI_API_KEY` + `FRONTIER_MODEL=gpt-5.5` in `.env` "
            "and re-run to get a side-by-side session, coverage ratio, and rubric scores.\n"
        )

    prompts_list = "\n".join(f"{i + 1}. {p}" for i, p in enumerate(data.get("turn_prompts", [])))

    md = f"""# Use Case Benchmark — Test-Plan Session (Pinned Function)

**Generated from:** `benchmarks/{RESULTS_FILE}`
**Self-hosted:** `{api_base()}` · `{served_model()}`
**Pinned fixture:** `{fixture_path}` ({fixture_chars} chars) — function `allocate_work_order`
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

{prompts_list}

---

## 3. Session results
{frontier_table}
{coverage_section(data)}
{quality_section(data)}
---

## 4. Prefix / session-growth notes

- Turn 1 prompt tokens: **{growth.get('turn1_prompt_tokens', 'N/A')}** (pinned fixture + first question)
- Turn 10 prompt tokens: **{growth.get('turn10_prompt_tokens', 'N/A')}** (pinned fixture + full 9-turn history)
- {growth.get('note', '')}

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
"""

    out = project_root() / "docs" / DOC_FILE
    out.write_text(md + "\n")
    print(f"==> Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
