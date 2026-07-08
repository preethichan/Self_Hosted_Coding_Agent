# Serving Efficiency (Phase 2)

Measure vLLM efficiency on the live JarvisLabs stack without changing server config.

**Endpoint:** `http://217.18.55.130:6006`  
**Model alias:** `qwen-coder-7b`  
**Context:** `max_model_len=32768` (native model max on L4 24GB)

---

## Does Phase 2 slow down Cursor?

| Component | Impact on daily use |
|-----------|---------------------|
| **Phase 2 scripts** | **No** — not installed as a service; you run them manually |
| **`scrape_metrics.py`** | **Zero** — one HTTP GET to `/metrics` |
| **Benchmark scripts** | **Temporary** — 5–10 API calls over ~1–2 min; may queue if you run while coding |
| **Docker / vLLM config** | **Unchanged** — Phase 2 does not restart the container |

**Recommendation:** Run `./scripts/run-phase2.sh` when Cursor is idle, or from the VM via SSH.

---

## Context length: maximum on this stack

| Setting | Value | Notes |
|---------|-------|-------|
| **VM today** | `32768` | Confirmed via `/v1/models` → `max_model_len` |
| **Model native max** | `32768` | `max_position_embeddings` in HuggingFace config |
| **128k (YaRN)** | Not viable on L4 24GB bf16 | KV cache alone can exceed remaining VRAM |

You are already at the **practical maximum** for this GPU + model + dtype combo.

### Tradeoffs if you tried to go higher

| Change | Upside | Downside |
|--------|--------|----------|
| **YaRN → 128k** | Cursor Agent might fit | OOM on L4; ~1–2pt quality loss on short tasks |
| **AWQ 4-bit + longer ctx** | More KV headroom | New model path, tool-calling re-validation |
| **Lower `max-model-len`** | Faster prefill, more concurrent users | Context errors return |
| **Higher `gpu-memory-utilization`** | Slightly more KV pool | Less margin → random OOM under load |
| **Bigger GPU (A10 24GB+ / A100)** | Room for 64k+ or concurrent agents | ~2–4× hourly cost |

---

## Run benchmarks

From Mac (with `.env` pointing at the VM):

```bash
cd vllm-cursor-coding-worker
source .venv/bin/activate
chmod +x scripts/run-phase2.sh
./scripts/run-phase2.sh
```

Or individually:

```bash
python scripts/scrape_metrics.py
python scripts/benchmark_continuous_batching.py
python scripts/benchmark_prefix_caching.py
```

Outputs land in `benchmarks/`:

| File | Contents |
|------|----------|
| `metrics_snapshot.json` | Prometheus gauges/counters + prefix hit rate |
| `continuous_batching_results.json` | 5 concurrent requests, wall time vs sequential |
| `prefix_caching_results.json` | Cold vs warm latency with shared system prompt |

---

## Metrics to cite (interview / write-up)

| Metric | Prometheus name | Meaning |
|--------|-----------------|---------|
| Requests in flight | `vllm:num_requests_running` | Continuous batching filling GPU slots |
| Queue depth | `vllm:num_requests_waiting` | Backpressure when overloaded |
| KV pressure | `vllm:kv_cache_usage_perc` | How full the KV pool is (1.0 = 100%) |
| Prefix queries | `vllm:prefix_cache_queries_total` | Tokens checked against prefix cache |
| Prefix hits | `vllm:prefix_cache_hits_total` | Tokens served from cache |
| Hit rate | `hits / queries` | Higher = Cursor-style repeated system prompts help |
| TTFT | `vllm:time_to_first_token_seconds` | Prefill + scheduling latency |

---

## Interpreting results

**Continuous batching:** Wall time for N parallel requests should be **much less** than the sum of individual latencies. Speedup ~2–4× on a single GPU is typical for medium generations.

**Prefix caching:** Second request with the same long system prompt should show **lower elapsed time** and rising `prefix_cache_hits_total` after `scrape_metrics.py`.

**KV usage:** With `max_model_len=32768`, idle server shows moderate `kv_cache_usage_perc`; long Agent sessions push this toward 1.0 and cause queueing or OOM.

---

## One-liner

> Phase 2 benchmarks vLLM’s continuous batching and prefix cache via Prometheus and controlled load tests — offline scripts only, no serving overhead — confirming 32k is the native context ceiling on L4 bf16.
