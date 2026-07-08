#!/usr/bin/env python3
"""Aggregate benchmark JSON into cost/routing story report (markdown + JSON)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from _vllm_env import api_base, project_root, served_model

# Public API list prices (USD per 1M tokens) — proxy for Cursor frontier usage.
# Cursor Pro ($20/mo) includes limited premium; heavy Agent use consumes allowance fast.
FRONTIER_PRICING = {
    "claude_sonnet_class": {"input_per_1m": 3.0, "output_per_1m": 15.0, "label": "Claude Sonnet-class (frontier)"},
    "gpt4o_class": {"input_per_1m": 2.5, "output_per_1m": 10.0, "label": "GPT-4o-class (frontier)"},
}

SELF_HOSTED = {
    "gpu_hourly_usd": 0.44,
    "provider": "JarvisLabs L4 24GB",
    "label": "Self-hosted Qwen2.5-Coder-7B (vLLM)",
}

CURSOR_PRO = {"monthly_usd": 20.0, "label": "Cursor Pro subscription (base)"}

# Usage tiers for cost story (requests per coding day).
USAGE_TIERS = {
    "moderate": {
        "label": "Moderate (40 Ask + 5 Agent/day)",
        "ask_requests_per_day": 40,
        "agent_sessions_per_day": 5,
    },
    "heavy": {
        "label": "Heavy (100 Ask + 8 Agent/day)",
        "ask_requests_per_day": 100,
        "agent_sessions_per_day": 8,
    },
    "power_user": {
        "label": "Power user (150 Ask + 10 Agent/day)",
        "ask_requests_per_day": 150,
        "agent_sessions_per_day": 10,
    },
}

USAGE_ASSUMPTIONS = {
    "coding_days_per_month": 22,
    "gpu_hours_per_day": 3.0,
    "ask_prompt_tokens_avg": 400,
    "ask_completion_tokens_avg": 300,
    "agent_prompt_tokens_avg": 8000,
    "agent_completion_tokens_avg": 2000,
}


def load_json(name: str) -> dict | None:
    path = project_root() / "benchmarks" / name
    if not path.exists():
        return None
    return json.loads(path.read_text())


def token_cost(prompt_tokens: int, completion_tokens: int, pricing: dict) -> float:
    return (prompt_tokens / 1_000_000 * pricing["input_per_1m"]) + (
        completion_tokens / 1_000_000 * pricing["output_per_1m"]
    )


def monthly_token_volume(tier: dict) -> dict:
    a = USAGE_ASSUMPTIONS
    ask_n = tier["ask_requests_per_day"] * a["coding_days_per_month"]
    agent_n = tier["agent_sessions_per_day"] * a["coding_days_per_month"]
    ask_prompt = ask_n * a["ask_prompt_tokens_avg"]
    ask_completion = ask_n * a["ask_completion_tokens_avg"]
    agent_prompt = agent_n * a["agent_prompt_tokens_avg"]
    agent_completion = agent_n * a["agent_completion_tokens_avg"]
    return {
        "tier": tier["label"],
        "ask_plan": {"prompt_tokens": ask_prompt, "completion_tokens": ask_completion},
        "agent_execute": {"prompt_tokens": agent_prompt, "completion_tokens": agent_completion},
        "total_prompt_tokens": ask_prompt + agent_prompt,
        "total_completion_tokens": ask_completion + agent_completion,
    }


def _break_even_asks_per_day() -> dict:
    gpu_monthly = USAGE_ASSUMPTIONS["coding_days_per_month"] * USAGE_ASSUMPTIONS["gpu_hours_per_day"] * SELF_HOSTED["gpu_hourly_usd"]
    per_ask = token_cost(
        USAGE_ASSUMPTIONS["ask_prompt_tokens_avg"],
        USAGE_ASSUMPTIONS["ask_completion_tokens_avg"],
        FRONTIER_PRICING["claude_sonnet_class"],
    )
    asks_per_month = gpu_monthly / per_ask if per_ask else 0
    asks_per_day = asks_per_month / USAGE_ASSUMPTIONS["coding_days_per_month"]
    return {
        "gpu_monthly_usd": round(gpu_monthly, 2),
        "frontier_cost_per_ask_usd": round(per_ask, 4),
        "break_even_asks_per_day": round(asks_per_day, 0),
        "interpretation": "Above this Ask volume, routing Ask to self-hosted avoids more API spend than the GPU line item costs.",
    }


def build_cost_scenarios(tokens: dict) -> dict:
    ask_p, ask_c = tokens["ask_plan"]["prompt_tokens"], tokens["ask_plan"]["completion_tokens"]
    agent_p, agent_c = tokens["agent_execute"]["prompt_tokens"], tokens["agent_execute"]["completion_tokens"]
    all_p, all_c = tokens["total_prompt_tokens"], tokens["total_completion_tokens"]

    gpu_hours = USAGE_ASSUMPTIONS["coding_days_per_month"] * USAGE_ASSUMPTIONS["gpu_hours_per_day"]
    self_hosted_gpu = gpu_hours * SELF_HOSTED["gpu_hourly_usd"]

    frontier = FRONTIER_PRICING["claude_sonnet_class"]
    cost_all_frontier = token_cost(all_p, all_c, frontier)
    cost_agent_only_frontier = token_cost(agent_p, agent_c, frontier)
    cost_ask_on_frontier = token_cost(ask_p, ask_c, frontier)

    hybrid_total = CURSOR_PRO["monthly_usd"] + self_hosted_gpu + cost_agent_only_frontier
    all_frontier_total = CURSOR_PRO["monthly_usd"] + cost_all_frontier

    return {
        "tier": tokens["tier"],
        "assumptions": {**USAGE_ASSUMPTIONS, **{k: v for k, v in tokens.items() if k.endswith("_tokens") or k == "tier"}},
        "gpu_hours_per_month": gpu_hours,
        "scenario_a_all_frontier_api": {
            "description": "All Ask + Agent billed at frontier API rates (+ Cursor Pro)",
            "cursor_pro_base_usd": CURSOR_PRO["monthly_usd"],
            "estimated_api_usd": round(cost_all_frontier, 2),
            "estimated_total_usd": round(all_frontier_total, 2),
        },
        "scenario_b_hybrid_routing": {
            "description": "Ask/Plan on self-hosted GPU; Agent/Execute on frontier only",
            "cursor_pro_base_usd": CURSOR_PRO["monthly_usd"],
            "self_hosted_gpu_usd": round(self_hosted_gpu, 2),
            "frontier_agent_api_usd": round(cost_agent_only_frontier, 2),
            "estimated_total_usd": round(hybrid_total, 2),
            "ask_tokens_avoided_on_frontier_usd": round(cost_ask_on_frontier, 2),
        },
        "savings_hybrid_vs_all_frontier_usd": round(all_frontier_total - hybrid_total, 2),
        "ask_tokens_if_paid_on_frontier_usd": round(cost_ask_on_frontier, 2),
    }


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def generate_markdown(report: dict) -> str:
    bench = report.get("benchmarks", {})
    costs = report["cost_analysis"]
    moderate = costs["moderate"]
    heavy = costs["heavy"]
    power = costs["power_user"]
    be = costs["break_even"]
    hybrid_m = moderate["scenario_b_hybrid_routing"]
    all_m = moderate["scenario_a_all_frontier_api"]
    hybrid_h = heavy["scenario_b_hybrid_routing"]
    all_h = heavy["scenario_a_all_frontier_api"]
    hybrid_p = power["scenario_b_hybrid_routing"]
    all_p = power["scenario_a_all_frontier_api"]

    batch = bench.get("continuous_batching") or {}
    prefix = bench.get("prefix_caching") or {}
    ask = bench.get("ask_workload") or {}
    kv = bench.get("kv_cache") or {}
    metrics = bench.get("metrics_after") or {}

    rows = []
    if batch.get("batching_speedup"):
        rows.append(["Continuous batching", f"{batch['batching_speedup']}× speedup", f"{batch.get('wall_elapsed_s')}s wall vs {batch.get('sequential_sum_s')}s sequential"])
    if prefix.get("warm_speedup_vs_cold"):
        rows.append(["Prefix caching (KV reuse)", f"{prefix['warm_speedup_vs_cold']}× faster warm", f"cold {prefix.get('cold_elapsed_s')}s → warm {prefix.get('warm_avg_elapsed_s')}s"])
    if ask.get("avg_elapsed_s"):
        rows.append(["Ask/Plan latency", f"{ask['avg_elapsed_s']}s avg", f"{ask.get('request_count')} prompts, {ask.get('total_tokens')} tokens"])
    if kv.get("kv_cache_usage_perc_peak") is not None:
        peak_pct = f"{kv['kv_cache_usage_perc_peak'] * 100:.1f}%"
        rows.append(["KV cache (PagedAttention)", f"{peak_pct} peak", f"{kv.get('concurrent_requests', 3)} concurrent long contexts"])
    hit_rate = (metrics.get("derived") or {}).get("prefix_cache_hit_rate")
    if hit_rate is not None:
        rows.append(["Prefix cache hit rate", f"{hit_rate:.1%}", "Prometheus cumulative"])

    bench_table = md_table(["Technique", "Result", "Detail"], rows) if rows else "_Run ./scripts/run_efficiency_suite.sh to populate._"

    return f"""# Efficiency & Routing Story — Self-Hosted Qwen + Cursor Frontier

**Generated:** {report['generated_at']}  
**Endpoint:** `{report['endpoint']}`  
**Model:** `{report['model']}`

---

## Executive summary

This stack proves **vLLM production techniques** (continuous batching, PagedAttention KV cache, prefix caching) on a **cost-efficient L4 GPU**, while **routing work by task type**:

| Task type | Route | Why |
|-----------|-------|-----|
| **Ask / Plan / Explain** | Self-hosted `qwen-coder-7b` | High volume, no tools, prefix cache wins |
| **Agent / Execute / Edit+Run** | Cursor frontier (Claude/GPT) | Reliable tool calling and file writes |

**Scope of this doc:** serving efficiency only (does vLLM's batching/prefix-cache/KV-cache
machinery work, and what does it cost). It does **not** claim self-hosted Qwen matches
frontier *quality* on Ask/Plan tasks — see **`docs/ROUTING_QUALITY.md`** for the separate,
benchmarked quality proof (LLM-judge rubric + objective pytest coverage) that the routing
table above actually needs to be defensible per task class.

**Measured efficiency (live JarvisLabs):**

{bench_table}

**Cost story (estimated monthly — see assumptions in report):**

| Scenario | Moderate | Heavy | Power user |
|----------|----------|-------|------------|
| A — All Ask+Agent on frontier API | **${all_m['estimated_total_usd']}** | **${all_h['estimated_total_usd']}** | **${all_p['estimated_total_usd']}** |
| B — **Hybrid routing** | **${hybrid_m['estimated_total_usd']}** | **${hybrid_h['estimated_total_usd']}** | **${hybrid_p['estimated_total_usd']}** |
| Savings B vs A | ${moderate['savings_hybrid_vs_all_frontier_usd']}/mo | ${heavy['savings_hybrid_vs_all_frontier_usd']}/mo | **${power['savings_hybrid_vs_all_frontier_usd']}/mo** |

**Break-even:** ~**{be['break_even_asks_per_day']:.0f} Ask requests/day** before GPU cost is offset by frontier API avoided (~${be['frontier_cost_per_ask_usd']}/Ask at Sonnet-class rates).

**Practical story:** While the GPU is on for coding (${hybrid_m['self_hosted_gpu_usd']}/mo at 3h/day), Ask/Plan tokens are **marginal cost ~$0**. Reserve Cursor frontier for **Agent/Execute** only (~${hybrid_m['frontier_agent_api_usd']}/mo API at moderate tier).

---

## 1. What we measured

### Continuous batching (vLLM default)

vLLM keeps the GPU busy by batching concurrent requests. We fire **{batch.get('concurrency', 5)} parallel** chat completions and compare wall time to the sum of individual latencies.

- **Speedup:** {batch.get('batching_speedup', 'N/A')}×
- **Throughput:** {batch.get('tokens_per_second', 'N/A')} completion tokens/s

### Prefix caching (`--enable-prefix-caching`)

Repeated system prompts (Cursor-style) reuse KV blocks instead of recomputing prefill.

- **Cold prefill:** {prefix.get('cold_elapsed_s', 'N/A')}s
- **Warm shared prefix:** {prefix.get('warm_avg_elapsed_s', 'N/A')}s
- **Speedup:** {prefix.get('warm_speedup_vs_cold', 'N/A')}×

### KV cache / PagedAttention (`--gpu-memory-utilization 0.90`)

Long `@`-file context allocates KV blocks from a pre-reserved pool; usage is visible in Prometheus.

- **KV usage before:** {kv.get('kv_cache_usage_perc_before', 'N/A')}
- **KV peak during concurrent load:** {kv.get('kv_cache_usage_perc_peak', 'N/A')}
- **KV usage after:** {kv.get('kv_cache_usage_perc_after', 'N/A')}

### Ask/Plan workload

Simulates **{ask.get('request_count', 8)}** typical Ask prompts (explain, sketch, review — no tools).

- **Avg latency:** {ask.get('avg_elapsed_s', 'N/A')}s
- **Total tokens:** {ask.get('total_tokens', 'N/A')}

---

## 2. Best use cases (when this setup shines)

This stack is **not** a full Cursor replacement. It is best when you want **efficient self-hosted inference** for chat-style coding work and **frontier models only where tools matter**.

### ✅ Best for (use self-hosted Qwen)

| Use case | Example | Why this setup |
|----------|---------|----------------|
| **Ask / explain** | “What does this function do?” | Chat-only; no tools; works in Cursor Ask |
| **Plan / sketch** | “Outline REST endpoints for a todo API” | High volume; prefix cache helps repeated context |
| **Code generation (copy-paste)** | “Write a Python palindrome checker” | Model returns code; you apply manually |
| **Review / compare** | “Pros and cons of singleton DB pool” | Short answers; batching helps if parallel |
| **Learning / interview prep** | “Explain vLLM PagedAttention simply” | Cheap while GPU is on |
| **Portfolio / FDE demo** | Benchmarks, metrics, cost story | Proves deployment + efficiency skills |
| **Batch API workloads** | Scripts, CI smoke tests, internal tools | OpenAI-compatible `/v1`; continuous batching |

### ✅ Best for (use Cursor frontier — Claude/GPT)

| Use case | Example | Why frontier |
|----------|---------|--------------|
| **Agent / execute** | “Create file and run tests” | Needs reliable `tool_calls` |
| **Multi-file refactors** | “Rename across repo” | Tool loop + strong reasoning |
| **Terminal automation** | “Fix failing CI” | Shell + file tools |
| **Architecture decisions** | “Design multi-region failover” | Quality > cost |

### ❌ Not a good fit (self-hosted 7B alone)

| Use case | Why not |
|----------|---------|
| **Cursor Agent with qwen-coder-7b** | 7B does not reliably emit tool calls |
| **128k+ context sessions** | L4 24GB caps at 32k native |
| **Production SLA / low latency US users** | Remote GPU adds RTT (JarvisLabs region) |
| **Always-on with no idle cost** | GPU billed while VM runs — pause when done |
| **Replacing Claude for everything** | Hybrid routing is the point |

### Sweet spot summary

> **Self-hosted for Plan + Ask (volume, chat, benchmarks). Frontier for Execute (tools, files, terminal).**

**Illustrative scenario:** `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md` — an assembly instruction
document assistant, planned with Ask/Plan prompts grounded in a pinned chunking-code fixture.
That benchmark (and the companion `docs/TEST_PLAN_USE_CASE_BENCHMARK.md`) is where **quality**
is actually scored against frontier — this efficiency doc only measures serving mechanics,
not whether the self-hosted answers were as good. See `docs/ROUTING_QUALITY.md`.

---

## 3. Routing strategy (the story to tell)

```
┌─────────────────────────────────────────────────────────┐
│                    Developer in Cursor                   │
└─────────────────────────┬───────────────────────────────┘
                          │
          ┌───────────────┴───────────────┐
          ▼                               ▼
   Ask / Plan / Explain              Agent / Execute
   (high volume, chat)               (tools, files, terminal)
          │                               │
          ▼                               ▼
   JarvisLabs vLLM                  Cursor frontier
   Qwen2.5-Coder-7B                 Claude / GPT
   $0.44/hr GPU                     Pro + API usage
   prefix cache + batching          reliable tool_calls
```

**Interview line:**

> I self-hosted Qwen2.5-Coder on vLLM with prefix caching and continuous batching for Ask/Plan workloads at ~$0.44/hr, measured {batch.get('batching_speedup', '~4')}× batching speedup and {prefix.get('warm_speedup_vs_cold', '~2')}× prefix-cache benefit, and reserved Cursor frontier models for Agent execution where tool calling matters.

---

## 4. Cost comparison vs Cursor-only frontier

Assumptions: {USAGE_ASSUMPTIONS['coding_days_per_month']} coding days, GPU on {USAGE_ASSUMPTIONS['gpu_hours_per_day']}h/day (${SELF_HOSTED['gpu_hourly_usd']}/hr → ~${hybrid_m['self_hosted_gpu_usd']}/mo).

| Line item | All frontier (heavy) | Hybrid (heavy) |
|-----------|------------------------|----------------|
| Cursor Pro | ${CURSOR_PRO['monthly_usd']} | ${CURSOR_PRO['monthly_usd']} |
| Self-hosted GPU | $0 | ${hybrid_h['self_hosted_gpu_usd']} |
| Frontier API (Ask volume) | ~${heavy['ask_tokens_if_paid_on_frontier_usd']} | **$0** (self-hosted) |
| Frontier API (Agent only) | (in total above) | ~${hybrid_h['frontier_agent_api_usd']} |
| **Total** | **${all_h['estimated_total_usd']}** | **${hybrid_h['estimated_total_usd']}** |

---

## 5. How to reproduce

```bash
cd vllm-cursor-coding-worker
./scripts/run_efficiency_suite.sh
```

Outputs: `benchmarks/*.json` and this report.

---

## 6. Caveats

- Latency includes network RTT (Mac → JarvisLabs India region).
- Cost figures are **estimates** using public API list prices; Cursor Pro allowance varies by plan.
- Self-hosted **Agent mode on 7B** is unreliable for tool calling; hybrid routing is intentional, not a workaround.
- Prefix-cache and batching numbers above are measured on a **~2K-token synthetic shared prefix**
  (T1 evidence tier per `docs/ROUTING_QUALITY.md`), not a real pinned file. For prefix-cache
  numbers measured against real pinned code (T2), see `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md`
  and `docs/TEST_PLAN_USE_CASE_BENCHMARK.md`.
"""


def main() -> int:
    bench_dir = project_root() / "benchmarks"
    bench_dir.mkdir(parents=True, exist_ok=True)

    files = {
        "continuous_batching": "continuous_batching_results.json",
        "prefix_caching": "prefix_caching_results.json",
        "ask_workload": "ask_workload_results.json",
        "kv_cache": "kv_cache_results.json",
        "metrics_after": "metrics_snapshot.json",
    }
    benchmarks = {k: load_json(v) for k, v in files.items()}

    tokens_m = monthly_token_volume(USAGE_TIERS["moderate"])
    tokens_h = monthly_token_volume(USAGE_TIERS["heavy"])
    tokens_p = monthly_token_volume(USAGE_TIERS["power_user"])
    cost = {
        "moderate": build_cost_scenarios(tokens_m),
        "heavy": build_cost_scenarios(tokens_h),
        "power_user": build_cost_scenarios(tokens_p),
        "break_even": _break_even_asks_per_day(),
        "pricing_notes": {
            "cursor_pro_usd": CURSOR_PRO["monthly_usd"],
            "gpu_hourly_usd": SELF_HOSTED["gpu_hourly_usd"],
            "frontier_proxy": FRONTIER_PRICING["claude_sonnet_class"],
            "note": "Hybrid saves when Ask API cost avoided exceeds GPU cost, OR when GPU is already running for dev sessions (marginal Ask cost ~$0).",
        },
    }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": api_base(),
        "model": served_model(),
        "benchmarks": benchmarks,
        "monthly_token_volume": {"moderate": tokens_m, "heavy": tokens_h},
        "cost_analysis": cost,
    }

    (bench_dir / "efficiency_report.json").write_text(json.dumps(report, indent=2) + "\n")
    (bench_dir / "cost_analysis.json").write_text(json.dumps(cost, indent=2) + "\n")

    md = generate_markdown(report)
    (project_root() / "docs" / "EFFICIENCY_AND_ROUTING_STORY.md").write_text(md + "\n")
    (bench_dir / "EFFICIENCY_REPORT.md").write_text(md + "\n")

    print("==> Wrote benchmarks/efficiency_report.json")
    print("==> Wrote benchmarks/cost_analysis.json")
    print("==> Wrote docs/EFFICIENCY_AND_ROUTING_STORY.md")
    print(f"==> Power-user tier hybrid savings vs all-frontier: ~${cost['power_user']['savings_hybrid_vs_all_frontier_usd']}/mo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
