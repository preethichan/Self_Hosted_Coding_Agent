#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env ]] && set -a && source .env && set +a
PY="${ROOT}/.venv/bin/python"
[[ -x "$PY" ]] || PY=python3
echo "==> Test-plan use-case benchmark (multi-turn, pinned function)"
"$PY" scripts/benchmark_test_plan_use_case.py
echo ""
echo "==> Scoring generated tests with pytest --cov"
"$PY" scripts/score_test_plan_coverage.py
echo ""
"$PY" scripts/generate_test_plan_report.py
echo "==> See docs/TEST_PLAN_USE_CASE_BENCHMARK.md"
