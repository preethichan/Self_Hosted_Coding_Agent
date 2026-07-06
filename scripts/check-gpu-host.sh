#!/usr/bin/env bash
# Run on JarvisLabs Ubuntu VM before first deploy.
set -euo pipefail

echo "==> GPU host preflight"

command -v docker >/dev/null || { echo "Install Docker"; exit 1; }
docker info >/dev/null || { echo "Start Docker"; exit 1; }

if ! command -v nvidia-smi >/dev/null; then
  echo "ERROR: nvidia-smi missing" >&2
  exit 1
fi
nvidia-smi

if ! docker run --rm --gpus all nvidia/cuda:12.0.0-base-ubuntu22.04 nvidia-smi >/dev/null 2>&1; then
  echo "ERROR: Docker GPU passthrough failed. Install NVIDIA Container Toolkit." >&2
  exit 1
fi
echo "==> Docker GPU passthrough OK"

CACHE="${HF_CACHE_PATH:-/data/hf-cache}"
sudo mkdir -p "$CACHE" 2>/dev/null || mkdir -p "$CACHE"
echo "==> Cache dir: $CACHE"
echo "==> Preflight passed. Run: ./scripts/up.sh"
