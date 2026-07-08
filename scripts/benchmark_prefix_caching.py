#!/usr/bin/env python3
"""Compare cold vs warm latency when reusing a long shared system prompt."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _vllm_env import api_base, openai_base, project_root, served_model

# ~2k tokens of stable prefix (repeated block). Real Cursor system prompts are much larger.
SYSTEM_BLOCK = (
    "You are a senior software engineer. Follow project conventions, write minimal diffs, "
    "and prefer existing abstractions. "
)
LONG_SYSTEM = (SYSTEM_BLOCK * 120).strip()
USER_PROMPTS = (
    "Summarize the coding guidelines above in one sentence.",
    "List three principles from the system message.",
)


def chat(session: requests.Session, user: str) -> dict:
    url = f"{openai_base()}/chat/completions"
    payload = {
        "model": served_model(),
        "messages": [
            {"role": "system", "content": LONG_SYSTEM},
            {"role": "user", "content": user},
        ],
        "max_tokens": 64,
        "temperature": 0.0,
    }
    t0 = time.perf_counter()
    resp = session.post(url, json=payload, timeout=300)
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    data = resp.json()
    usage = data.get("usage") or {}
    return {
        "elapsed_s": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
    }


def main() -> int:
    print(f"==> Prefix caching benchmark: {api_base()}")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    runs = []
    for i, user in enumerate(USER_PROMPTS):
        label = "cold" if i == 0 else "warm_shared_prefix"
        print(f"    run {i + 1} ({label})...")
        row = chat(session, user)
        row["label"] = label
        runs.append(row)
        print(f"      {row['elapsed_s']}s, prompt_tokens={row['prompt_tokens']}")

    cold = runs[0]["elapsed_s"]
    warm_avg = sum(r["elapsed_s"] for r in runs[1:]) / max(len(runs) - 1, 1)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "base_url": api_base(),
        "model": served_model(),
        "system_prompt_chars": len(LONG_SYSTEM),
        "runs": runs,
        "cold_elapsed_s": cold,
        "warm_avg_elapsed_s": round(warm_avg, 3),
        "warm_speedup_vs_cold": round(cold / warm_avg, 2) if warm_avg else None,
        "note": "Run scripts/scrape_metrics.py after this for prefix_cache_hits_total.",
    }

    out_path = project_root() / "benchmarks" / "prefix_caching_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n")

    print(f"==> Cold: {cold}s, warm avg: {warm_avg:.3f}s, speedup: {summary['warm_speedup_vs_cold']}x")
    print(f"==> Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
