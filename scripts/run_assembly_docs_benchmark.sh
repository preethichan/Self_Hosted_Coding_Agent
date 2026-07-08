#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ -f .env ]] && set -a && source .env && set +a
PY="${ROOT}/.venv/bin/python"
[[ -x "$PY" ]] || PY=python3
echo "==> Assembly instruction document assistant — Ask/Plan benchmark"
"$PY" scripts/benchmark_assembly_docs_use_case.py
"$PY" scripts/generate_assembly_docs_report.py
echo "==> See docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md"
