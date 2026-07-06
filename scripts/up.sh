#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: docker not found." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "ERROR: docker daemon not running." >&2
  exit 1
fi

if command -v nvidia-smi >/dev/null 2>&1; then
  echo "==> GPU detected:"
  nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || true
else
  echo "WARNING: nvidia-smi not found. vLLM requires an NVIDIA GPU on Linux." >&2
fi

bash scripts/prepull-model.sh

echo "==> Starting vLLM (docker compose up -d)..."
docker compose up -d

echo "==> Waiting for healthy container (may take several minutes on first start)..."
TRIES=60
for i in $(seq 1 "$TRIES"); do
  STATUS="$(docker inspect -f '{{.State.Health.Status}}' vllm-coder 2>/dev/null || echo "unknown")"
  if [[ "$STATUS" == "healthy" ]]; then
    echo "==> vLLM is healthy."
    docker compose ps
    echo ""
    echo "Next: copy JarvisLabs API URL (port ${HOST_PORT:-6006}) and run: ./scripts/smoke-test.sh"
    exit 0
  fi
  echo "    attempt ${i}/${TRIES}: health=${STATUS}"
  sleep 15
done

echo "ERROR: vLLM did not become healthy in time. Check: ./scripts/logs.sh" >&2
exit 1
