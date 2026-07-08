#!/usr/bin/env python3
"""Fire concurrent chat requests and measure batching throughput."""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _vllm_env import api_base, openai_base, project_root, served_model

CONCURRENCY = 5
MAX_TOKENS = 128
PROMPT = "Write a Python function that merges two sorted lists. Include docstring only, no explanation."


def chat_request(session: requests.Session, idx: int) -> dict:
    url = f"{openai_base()}/chat/completions"
    payload = {
        "model": served_model(),
        "messages": [{"role": "user", "content": f"{PROMPT} (variant {idx})"}],
        "max_tokens": MAX_TOKENS,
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
        "elapsed_s": round(elapsed, 3),
        "completion_tokens": usage.get("completion_tokens"),
        "prompt_tokens": usage.get("prompt_tokens"),
    }


def main() -> int:
    print(f"==> Continuous batching benchmark: {CONCURRENCY} concurrent requests")
    print(f"    target: {api_base()}")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    wall_start = time.perf_counter()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        futures = [pool.submit(chat_request, session, i) for i in range(CONCURRENCY)]
        for fut in as_completed(futures):
            row = fut.result()
            results.append(row)
            print(f"    request {row['index']} done in {row['elapsed_s']}s")

    wall_elapsed = time.perf_counter() - wall_start
    results.sort(key=lambda r: r["index"])
    completion_tokens = sum(r["completion_tokens"] or 0 for r in results)
    sequential_estimate = sum(r["elapsed_s"] for r in results)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "base_url": api_base(),
        "model": served_model(),
        "concurrency": CONCURRENCY,
        "wall_elapsed_s": round(wall_elapsed, 3),
        "sequential_sum_s": round(sequential_estimate, 3),
        "batching_speedup": round(sequential_estimate / wall_elapsed, 2) if wall_elapsed else None,
        "total_completion_tokens": completion_tokens,
        "tokens_per_second": round(completion_tokens / wall_elapsed, 2) if wall_elapsed else None,
        "requests": results,
    }

    out_path = project_root() / "benchmarks" / "continuous_batching_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n")

    print(f"==> Wall time: {summary['wall_elapsed_s']}s (sequential sum {summary['sequential_sum_s']}s)")
    print(f"==> Speedup vs sequential: {summary['batching_speedup']}x")
    print(f"==> Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
