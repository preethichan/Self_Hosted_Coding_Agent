#!/usr/bin/env python3
"""Simulate Ask/Plan-style coding prompts (no tools). Measures latency and token cost."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _vllm_env import api_base, openai_base, project_root, served_model

# Typical Ask/Plan tasks — high volume, low tool need (route to self-hosted).
ASK_PROMPTS = (
    "Explain what a Python decorator does in 3 bullet points.",
    "Write a one-line bash command to find all .py files modified in the last 7 days.",
    "What is the difference between list and tuple in Python?",
    "Sketch a REST API design for a todo app (endpoints only, no code).",
    "Review this pattern: use singleton for DB pool — pros and cons in 4 lines.",
    "How would you structure a Dockerfile for a FastAPI app?",
    "Give pseudocode for binary search on a sorted array.",
    "What AWS service would you use for async job queues and why?",
)


def run_ask(session: requests.Session, prompt: str, idx: int) -> dict:
    url = f"{openai_base()}/chat/completions"
    payload = {
        "model": served_model(),
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 256,
        "temperature": 0.2,
    }
    t0 = time.perf_counter()
    resp = session.post(url, json=payload, timeout=300)
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    data = resp.json()
    usage = data.get("usage") or {}
    return {
        "index": idx,
        "task_type": "ask_plan",
        "prompt_preview": prompt[:80],
        "elapsed_s": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
    }


def main() -> int:
    print(f"==> Ask/Plan workload benchmark ({len(ASK_PROMPTS)} prompts)")
    print(f"    target: {api_base()}")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    results = []
    for i, prompt in enumerate(ASK_PROMPTS):
        row = run_ask(session, prompt, i)
        results.append(row)
        print(f"    [{i + 1}/{len(ASK_PROMPTS)}] {row['elapsed_s']}s, tokens={row['total_tokens']}")

    total_prompt = sum(r["prompt_tokens"] for r in results)
    total_completion = sum(r["completion_tokens"] for r in results)
    total_elapsed = sum(r["elapsed_s"] for r in results)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "base_url": api_base(),
        "model": served_model(),
        "workload": "ask_plan",
        "request_count": len(results),
        "total_elapsed_s": round(total_elapsed, 3),
        "avg_elapsed_s": round(total_elapsed / len(results), 3),
        "total_prompt_tokens": total_prompt,
        "total_completion_tokens": total_completion,
        "total_tokens": total_prompt + total_completion,
        "requests": results,
    }

    out_path = project_root() / "benchmarks" / "ask_workload_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"==> Avg latency: {summary['avg_elapsed_s']}s, total tokens: {summary['total_tokens']}")
    print(f"==> Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
