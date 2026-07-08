#!/usr/bin/env python3
"""Snapshot key vLLM Prometheus metrics to benchmarks/metrics_snapshot.json."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests  # noqa: F401 — import check for deps
except ImportError:
    print("Install deps: python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(1)

from _metrics import KEY_METRICS, fetch_metrics_snapshot
from _vllm_env import api_base, metrics_url, project_root


def main() -> int:
    print(f"==> Scraping metrics: {metrics_url()}")
    snapshot = fetch_metrics_snapshot()
    snapshot["timestamp"] = datetime.now(timezone.utc).isoformat()
    values = snapshot["metrics"]

    out_dir = project_root() / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "metrics_snapshot.json"
    out_path.write_text(json.dumps(snapshot, indent=2) + "\n")

    print(f"==> Wrote {out_path}")
    for name in KEY_METRICS:
        matched = {k: v for k, v in values.items() if k.startswith(name)}
        if matched:
            for k, v in sorted(matched.items()):
                print(f"    {k} = {v}")
    rate = snapshot["derived"]["prefix_cache_hit_rate"]
    if rate is not None:
        print(f"    prefix_cache_hit_rate = {rate:.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
