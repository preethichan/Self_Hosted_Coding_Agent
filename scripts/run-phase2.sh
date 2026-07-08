#!/usr/bin/env bash
# Run Phase 2 benchmarks against VLLM_URL or VLLM_PUBLIC_URL from .env.
# Does NOT change vLLM config or restart the container.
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

echo "==> Phase 2 benchmarks (read-only metrics + short-lived load)"
echo "    Tip: avoid running while actively using Cursor — benchmarks add concurrent requests."
echo ""

"$PYTHON" scripts/scrape_metrics.py
echo ""
"$PYTHON" scripts/benchmark_continuous_batching.py
echo ""
"$PYTHON" scripts/benchmark_prefix_caching.py
echo ""
"$PYTHON" scripts/scrape_metrics.py

echo ""
echo "==> Phase 2 complete. Results in benchmarks/*.json — see docs/serving-efficiency.md"
