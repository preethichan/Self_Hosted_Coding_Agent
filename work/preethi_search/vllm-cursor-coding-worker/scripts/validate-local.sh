#!/usr/bin/env bash
# Mac / CI checks without GPU. Does NOT start vLLM.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
FAIL=0

pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*" >&2; FAIL=1; }

echo "==> Local validation (no GPU required)"
echo "    Project: $ROOT"
echo ""

for f in docker-compose.yaml .env.example requirements.txt; do
  [[ -f "$f" ]] && pass "found $f" || fail "missing $f"
done

for s in scripts/prepull-model.sh scripts/up.sh scripts/down.sh scripts/smoke-test.sh scripts/logs.sh scripts/validate-local.sh; do
  if [[ -x "$s" ]] || [[ -f "$s" ]]; then
    bash -n "$s" && pass "bash syntax $s" || fail "bash syntax $s"
  else
    fail "missing $s"
  fi
done

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose config >/dev/null && pass "docker compose config" || fail "docker compose config"
else
  echo "SKIP: docker not available (optional on Mac)"
fi

if [[ -d .venv ]]; then
  .venv/bin/python -c "import openai, requests" && pass "venv imports" || fail "venv imports"
else
  fail ".venv not found — run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
fi

.venv/bin/python -m py_compile scripts/smoke-test.py && pass "smoke-test.py syntax" || fail "smoke-test.py"

if curl -sf --connect-timeout 2 "${VLLM_URL:-http://127.0.0.1:9}/health" >/dev/null 2>&1; then
  pass "vLLM reachable — running full smoke-test"
  bash scripts/smoke-test.sh
else
  echo "SKIP: vLLM not running (expected on Mac without GPU)"
fi

echo ""
if [[ "$FAIL" -eq 0 ]]; then
  echo "==> All local checks passed. Ready for JarvisLabs GPU deploy."
  exit 0
fi
echo "==> Some checks failed." >&2
exit 1
