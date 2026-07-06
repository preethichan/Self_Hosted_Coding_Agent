#!/usr/bin/env bash
# Test /health, /v1/models, and one chat completion.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

BASE="${VLLM_PUBLIC_URL:-${VLLM_URL:-http://localhost:8000}}"
BASE="${BASE%/}"

echo "==> Smoke test against: ${BASE}"

echo "--- GET /health"
curl -sf "${BASE}/health" && echo ""

echo "--- GET /v1/models"
curl -sf "${BASE}/v1/models" | head -c 500
echo ""

echo "--- POST /v1/chat/completions"
curl -sf "${BASE}/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{
    \"model\": \"${MODEL_ID:-Qwen/Qwen2.5-Coder-7B-Instruct}\",
    \"messages\": [{\"role\": \"user\", \"content\": \"Write a one-line Python hello world.\"}],
    \"max_tokens\": 64,
    \"temperature\": 0.2
  }" | head -c 800
echo ""
echo "==> Smoke test passed."
