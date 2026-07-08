#!/usr/bin/env bash
# Full routing-quality proof suite: code-grounded assembly-docs benchmark
# (Option B: pinned chunker fixture + frontier rubric judge) plus the
# multi-turn test-plan benchmark (pinned function + objective pytest coverage).
#
# Requires OPENAI_API_KEY (+ optional FRONTIER_MODEL, default gpt-5.5) in .env
# for the frontier comparison, LLM-judge quality scoring, and coverage ratio.
# Without it, both benchmarks still run self-hosted-only and report cost/latency,
# but routing_recommendation / coverage_ratio will be "unscored".
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PYTHON="${ROOT}/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON=python3
fi

if [[ -z "${OPENAI_API_KEY:-}" ]]; then
  echo "NOTE: OPENAI_API_KEY not set — frontier comparison, LLM-judge quality"
  echo "      scoring, and coverage_ratio will be skipped/unscored this run."
  echo ""
fi

echo "=========================================="
echo " Routing Quality Proof Suite"
echo " Target: ${VLLM_URL:-${VLLM_PUBLIC_URL:-localhost}}"
echo "=========================================="
echo ""

echo "--- [1/2] Assembly-docs benchmark (code-grounded, pinned chunker fixture)"
"$PYTHON" scripts/benchmark_assembly_docs_use_case.py
"$PYTHON" scripts/generate_assembly_docs_report.py
echo ""

echo "--- [2/2] Test-plan benchmark (multi-turn, pinned function, pytest coverage)"
"$PYTHON" scripts/benchmark_test_plan_use_case.py
"$PYTHON" scripts/score_test_plan_coverage.py
"$PYTHON" scripts/generate_test_plan_report.py
echo ""

echo "--- Manual spot-check template"
"$PYTHON" scripts/generate_quality_human_review.py
echo ""

echo "==> Done."
echo "==> Read docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md"
echo "==> Read docs/TEST_PLAN_USE_CASE_BENCHMARK.md"
echo "==> Read benchmarks/quality_human_review.md"
echo "==> Read docs/ROUTING_QUALITY.md for the combined routing table + evidence tiers"
