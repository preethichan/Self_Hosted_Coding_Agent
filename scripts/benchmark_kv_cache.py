#!/usr/bin/env python3
"""Show KV cache pressure under concurrent long-context load."""
from __future__ import annotations

import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _metrics import fetch_metrics_snapshot
from _vllm_env import api_base, openai_base, project_root, served_model

CONTEXT_BLOCK = (
    "def handler(event):\n    return process(event['id'])\n"
)
LONG_CONTEXT = (CONTEXT_BLOCK * 250).strip()
CONCURRENT = 3
MAX_KV_SAMPLES = 8


def long_context_request(session: requests.Session, idx: int) -> dict:
    url = f"{openai_base()}/chat/completions"
    payload = {
        "model": served_model(),
        "messages": [
            {
                "role": "user",
                "content": f"File {idx} context:\n{LONG_CONTEXT}\n\nOne-sentence summary.",
            },
        ],
        "max_tokens": 32,
        "temperature": 0.0,
    }
    t0 = time.perf_counter()
    resp = session.post(url, json=payload, timeout=300)
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    usage = resp.json().get("usage") or {}
    return {
        "index": idx,
        "elapsed_s": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens"),
    }


def main() -> int:
    print(f"==> KV cache pressure benchmark: {api_base()} ({CONCURRENT} concurrent long prompts)")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    before = fetch_metrics_snapshot()
    kv_before = before["derived"].get("kv_cache_usage_perc")
    print(f"    KV usage before: {kv_before}")

    kv_samples: list[dict] = []
    stop = threading.Event()

    def poll_kv() -> None:
        while not stop.is_set():
            snap = fetch_metrics_snapshot()
            kv = snap["derived"].get("kv_cache_usage_perc")
            running = sum(v for k, v in snap["metrics"].items() if k.startswith("vllm:num_requests_running"))
            kv_samples.append({"kv_cache_usage_perc": kv, "num_requests_running": running})
            if len(kv_samples) >= MAX_KV_SAMPLES:
                break
            time.sleep(0.4)

    poll_thread = threading.Thread(target=poll_kv, daemon=True)
    poll_thread.start()

    with ThreadPoolExecutor(max_workers=CONCURRENT) as pool:
        results = list(pool.map(lambda i: long_context_request(session, i), range(CONCURRENT)))

    stop.set()
    poll_thread.join(timeout=2)

    after = fetch_metrics_snapshot()
    kv_after = after["derived"].get("kv_cache_usage_perc")
    peak_kv = max((s["kv_cache_usage_perc"] or 0) for s in kv_samples) if kv_samples else kv_after
    peak_running = max((s["num_requests_running"] or 0) for s in kv_samples) if kv_samples else None

    print(f"    Peak KV during load: {peak_kv} (requests running up to {peak_running})")
    print(f"    KV usage after: {kv_after}")

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "base_url": api_base(),
        "model": served_model(),
        "concept": "PagedAttention KV pool (--gpu-memory-utilization 0.90)",
        "concurrent_requests": CONCURRENT,
        "context_chars_per_request": len(LONG_CONTEXT),
        "requests": results,
        "kv_cache_usage_perc_before": kv_before,
        "kv_cache_usage_perc_peak": peak_kv,
        "kv_cache_usage_perc_after": kv_after,
        "peak_num_requests_running": peak_running,
        "kv_samples_during_load": kv_samples,
        "interpretation": "Peak kv_cache_usage_perc during concurrent long prefills shows PagedAttention block allocation; value returns lower after requests complete.",
    }

    out_path = project_root() / "benchmarks" / "kv_cache_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"==> Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
