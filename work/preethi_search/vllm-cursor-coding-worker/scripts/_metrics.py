"""Prometheus /metrics helpers for benchmarks."""
from __future__ import annotations

import re

import requests

from _vllm_env import api_base, metrics_url

KEY_METRICS = (
    "vllm:num_requests_running",
    "vllm:num_requests_waiting",
    "vllm:kv_cache_usage_perc",
    "vllm:prefix_cache_queries_total",
    "vllm:prefix_cache_hits_total",
    "vllm:prompt_tokens_total",
    "vllm:generation_tokens_total",
    "vllm:request_success_total",
)


def parse_prometheus(text: str) -> dict[str, float]:
    values: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([a-zA-Z0-9_:]+)(\{[^}]*\})?\s+([0-9.eE+-]+)$", line)
        if not match:
            continue
        name, labels, raw = match.group(1), match.group(2) or "", match.group(3)
        if name not in KEY_METRICS:
            continue
        key = name if not labels else f"{name}{labels}"
        values[key] = float(raw)
    return values


def prefix_hit_rate(values: dict[str, float]) -> float | None:
    queries = sum(v for k, v in values.items() if k.startswith("vllm:prefix_cache_queries_total"))
    hits = sum(v for k, v in values.items() if k.startswith("vllm:prefix_cache_hits_total"))
    if queries <= 0:
        return None
    return hits / queries


def kv_cache_usage(values: dict[str, float]) -> float | None:
    for key, val in values.items():
        if key.startswith("vllm:kv_cache_usage_perc"):
            return val
    return None


def fetch_metrics_snapshot() -> dict:
    resp = requests.get(metrics_url(), timeout=30)
    resp.raise_for_status()
    values = parse_prometheus(resp.text)
    return {
        "base_url": api_base(),
        "metrics": values,
        "derived": {
            "prefix_cache_hit_rate": prefix_hit_rate(values),
            "kv_cache_usage_perc": kv_cache_usage(values),
        },
    }
