# Efficiency & Routing Story — Self-Hosted Qwen + Cursor Frontier

**Generated:** 2026-07-06T15:28:23.535020+00:00  
**Endpoint:** `http://<your-jarvislabs-ip>:6006`  
**Model:** `qwen-coder-7b`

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

| Technique | Result | Detail |
| --- | --- | --- |
| Continuous batching | 4.67× speedup | 5.413s wall vs 25.296s sequential |
| Prefix caching (KV reuse) | 1.15× faster warm | cold 2.196s → warm 1.905s |
| Ask/Plan latency | 11.395s avg | 8 prompts, 1911 tokens |
| KV cache (PagedAttention) | 11.6% peak | 3 concurrent long contexts |
| Prefix cache hit rate | 50.1% | Prometheus cumulative |

**Cost story (estimated monthly — see assumptions in report):**

| Scenario | Moderate | Heavy | Power user |
|----------|----------|-------|------------|
| A — All Ask+Agent on frontier API | **$30.96** | **$42.04** | **$50.69** |
| B — **Hybrid routing** | **$54.98** | **$58.54** | **$60.92** |
| Savings B vs A | $-24.02/mo | $-16.5/mo | **$-10.23/mo** |

**Break-even:** ~**232 Ask requests/day** before GPU cost is offset by frontier API avoided (~$0.0057/Ask at Sonnet-class rates).

**Practical story:** While the GPU is on for coding ($29.04/mo at 3h/day), Ask/Plan tokens are **marginal cost ~$0**. Reserve Cursor frontier for **Agent/Execute** only (~$5.94/mo API at moderate tier).

---

## 1. What we measured

### Continuous batching (vLLM default)

vLLM keeps the GPU busy by batching concurrent requests. We fire **5 parallel** chat completions and compare wall time to the sum of individual latencies.

- **Speedup:** 4.67×
- **Throughput:** 71.86 completion tokens/s

### Prefix caching (`--enable-prefix-caching`)

Repeated system prompts (Cursor-style) reuse KV blocks instead of recomputing prefill.

- **Cold prefill:** 2.196s
- **Warm shared prefix:** 1.905s
- **Speedup:** 1.15×

### KV cache / PagedAttention (`--gpu-memory-utilization 0.90`)

Long `@`-file context allocates KV blocks from a pre-reserved pool; usage is visible in Prometheus.

- **KV usage before:** 0.0
- **KV peak during concurrent load:** 0.11555360281195082
- **KV usage after:** 0.0

### Ask/Plan workload

Simulates **8** typical Ask prompts (explain, sketch, review — no tools).

- **Avg latency:** 11.395s
- **Total tokens:** 1911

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

> I self-hosted Qwen2.5-Coder on vLLM with prefix caching and continuous batching for Ask/Plan workloads at ~$0.44/hr, measured 4.67× batching speedup and 1.15× prefix-cache benefit, and reserved Cursor frontier models for Agent execution where tool calling matters.

---

## 4. Cost comparison vs Cursor-only frontier

Assumptions: 22 coding days, GPU on 3.0h/day ($0.44/hr → ~$29.04/mo).

| Line item | All frontier (heavy) | Hybrid (heavy) |
|-----------|------------------------|----------------|
| Cursor Pro | $20.0 | $20.0 |
| Self-hosted GPU | $0 | $29.04 |
| Frontier API (Ask volume) | ~$12.54 | **$0** (self-hosted) |
| Frontier API (Agent only) | (in total above) | ~$9.5 |
| **Total** | **$42.04** | **$58.54** |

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

