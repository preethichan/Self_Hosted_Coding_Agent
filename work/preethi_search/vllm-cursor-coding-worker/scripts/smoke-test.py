#!/usr/bin/env python3
"""OpenAI-client smoke test (uses project .venv if activated)."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

try:
    from openai import OpenAI
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)


def load_dotenv_simple(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    load_dotenv_simple(root / ".env")

    base = os.environ.get("VLLM_PUBLIC_URL") or os.environ.get("VLLM_URL", "http://localhost:8000")
    base = base.rstrip("/") + "/v1"
    model = os.environ.get("MODEL_ID", "Qwen/Qwen2.5-Coder-7B-Instruct")

    client = OpenAI(base_url=base, api_key="unused")

    print(f"==> OpenAI client smoke test: {base}")
    t0 = time.time()
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "Say OK in one word."}],
        max_tokens=8,
        temperature=0.0,
    )
    elapsed = time.time() - t0
    text = resp.choices[0].message.content or ""
    print(f"Response ({elapsed:.2f}s): {text.strip()}")
    print(f"Tokens: prompt={resp.usage.prompt_tokens} completion={resp.usage.completion_tokens}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
