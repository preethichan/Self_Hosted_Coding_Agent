#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

_CLI_MODEL_ID="${MODEL_ID:-}"
_CLI_HF_CACHE_PATH="${HF_CACHE_PATH:-}"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

[[ -n "$_CLI_MODEL_ID" ]] && MODEL_ID="$_CLI_MODEL_ID"
[[ -n "$_CLI_HF_CACHE_PATH" ]] && HF_CACHE_PATH="$_CLI_HF_CACHE_PATH"

MODEL_ID="${MODEL_ID:-Qwen/Qwen2.5-Coder-7B-Instruct}"
HF_CACHE_PATH="${HF_CACHE_PATH:-./data/hf-cache}"
mkdir -p "$HF_CACHE_PATH"

echo "==> Pre-pull model: ${MODEL_ID}"
echo "    Cache path: ${HF_CACHE_PATH}"

docker run --rm \
  -v "${HF_CACHE_PATH}:/root/.cache/huggingface" \
  -e HF_TOKEN="${HF_TOKEN:-}" \
  -e HUGGING_FACE_HUB_TOKEN="${HF_TOKEN:-}" \
  python:3.11-slim \
  bash -c "pip install -q huggingface_hub && python -c \"from huggingface_hub import snapshot_download; snapshot_download('${MODEL_ID}', cache_dir='/root/.cache/huggingface')\""

echo "==> Pre-pull complete."
