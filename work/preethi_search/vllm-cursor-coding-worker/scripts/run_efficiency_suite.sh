#!/usr/bin/env bash
# Full efficiency proof suite: batching, prefix cache, KV cache, Ask workload, cost report.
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

echo "=========================================="
echo " vLLM Efficiency & Routing Proof Suite"
echo " Target: ${VLLM_URL:-${VLLM_PUBLIC_URL:-localhost}}"
echo "=========================================="
echo ""
echo "Tests: continuous batching | prefix cache | KV cache | Ask workload | cost report"
echo "Tip: run when VM is idle for stable numbers."
echo ""

"$PYTHON" scripts/scrape_metrics.py
echo ""
"$PYTHON" scripts/benchmark_continuous_batching.py
echo ""
"$PYTHON" scripts/benchmark_prefix_caching.py
echo ""
"$PYTHON" scripts/benchmark_kv_cache.py
echo ""
"$PYTHON" scripts/benchmark_ask_workload.py
echo ""
"$PYTHON" scripts/scrape_metrics.py
echo ""
"$PYTHON" scripts/generate_efficiency_report.py

echo ""
echo "==> Done. Read docs/EFFICIENCY_AND_ROUTING_STORY.md"
