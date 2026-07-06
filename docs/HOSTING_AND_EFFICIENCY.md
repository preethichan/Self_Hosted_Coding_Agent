# How We Hosted Qwen2.5-Coder-7B and Why It Is Efficient

**Live endpoint (JarvisLabs):** `http://<your-jarvislabs-ip>:6006/v1`  
**Cursor model name:** `qwen-coder-7b`  
**Stack:** JarvisLabs L4 GPU · Ubuntu · Docker · vLLM · OpenAI-compatible API

---

## 1. What we built

We self-hosted a **coding LLM** for daily use in **Cursor**, not via OpenAI/Anthropic APIs.

| Layer | Choice |
|-------|--------|
| **Cloud** | JarvisLabs GPU VM (`vllm-setup`, 1× NVIDIA L4 24GB, IN2) |
| **OS** | Ubuntu 22.04 |
| **Runtime** | Docker Compose |
| **Inference engine** | vLLM (`vllm/vllm-openai:latest`) |
| **Model** | `Qwen/Qwen2.5-Coder-7B-Instruct` (bf16, ~10GB VRAM) |
| **API** | OpenAI-compatible `/v1/chat/completions` on port **6006** |
| **Client** | Cursor IDE (Override OpenAI Base URL) |

**No Kubernetes, no webapp.** vLLM is the HTTP server.

---

## 2. Architecture

```
Cursor (Mac)
    │  HTTP POST /v1/chat/completions
    ▼
<your-jarvislabs-ip>:6006  (JarvisLabs public IP)
    ▼
Docker: vllm-coder container
    ├── vLLM server (port 8000 inside container)
    ├── Persistent cache: /data/hf-cache → HuggingFace weights
    └── NVIDIA L4 GPU
```

**Project repo:** `vllm-cursor-coding-worker/`  
**Deploy scripts:** `scripts/up.sh`, `scripts/smoke-test.sh`

---

## 3. How we deployed (summary)

1. Created JarvisLabs **L4 VM** (~$0.44/hr on-demand)
2. Added **SSH key** in JarvisLabs settings
3. Copied project to VM with `rsync` (exclude `.venv`)
4. Fixed Docker permissions (`ubuntu` user → `docker` group)
5. Ran `./scripts/up.sh`:
   - Pre-downloaded model to `/data/hf-cache` (survives restarts)
   - Pulled vLLM image
   - Started container with GPU, `shm_size: 2gb`, healthcheck
6. Verified with `./scripts/smoke-test.sh`
7. Connected Cursor to public API URL

**First boot:** ~10–20 min (model download + load).  
**Restart with cache:** ~2–5 min.

---

## 4. Why this setup is efficient

vLLM includes production inference optimizations **by default** (no custom code):

| Technique | What it does | Enabled how |
|-----------|--------------|-------------|
| **Continuous batching** | Keeps GPU busy; refills slots when requests finish | Built into vLLM (always on) |
| **PagedAttention** | KV cache in fixed memory blocks; less fragmentation | Built into vLLM (always on) |
| **Prefix caching** | Reuses KV for shared prompt prefixes | `--enable-prefix-caching` |
| **Chunked prefill** | Long prompts don’t block generation | `--enable-chunked-prefill` |
| **Weight cache (disk)** | No re-download on container restart | Docker volume `/data/hf-cache` |
| **GPU memory budget** | More room for KV cache vs weights | `--gpu-memory-utilization 0.90` |
| **Context cap** | Native model max on L4 | `--max-model-len 32768` |

### Cost efficiency (POC scale)

| Item | Approximate |
|------|-------------|
| JarvisLabs L4 | ~$0.44/hr |
| Qwen2.5-Coder-7B | Strong coding quality for 7B size |
| vs Cursor Pro + API | Cheaper at heavy daily use; you pay GPU only while VM runs |

**Rule:** Pause/stop the JarvisLabs VM when not coding.

### Latency notes

- Remote GPU adds network RTT (India region → US user)
- First token after cold start slower; warms up with use
- Prefix caching helps when Cursor sends repeated system/context prefixes

---

## 5. Cursor configuration (working setup)

| Setting | Value |
|---------|--------|
| **Override OpenAI Base URL** | ON → `http://<your-jarvislabs-ip>:6006/v1` |
| **OpenAI API Key** | ON → `sk-not-needed` (any `sk-` prefix string) |
| **Model name** | `qwen-coder-7b` (short alias; avoids `/` issues in Cursor) |
| **Chat mode** | Use **Ask** (`Cmd+L`), not **Agent/Composer** |

### Why Ask mode?

Cursor **Agent/Composer** often uses OpenAI’s Responses API format or Cursor’s own backend. Custom vLLM endpoints work best in **Ask / chat** mode with standard `/v1/chat/completions`.

### Best use cases (quick reference)

| Route to **self-hosted** (`qwen-coder-7b`, Ask) | Route to **Cursor frontier** (Agent) |
|--------------------------------------------------|--------------------------------------|
| Explain, plan, sketch, review | Edit files, run terminal, multi-step execute |
| Generate code you copy/apply | Refactors across repo |
| High-volume Q&A while GPU is on | Reliable tool calling |

**Full tables:** `docs/EFFICIENCY_AND_ROUTING_STORY.md` → **§2 Best use cases**.

---

## 6. Troubleshooting “model not found”

The API is healthy if this works:

```bash
curl http://<your-jarvislabs-ip>:6006/v1/models
# Should show: "id": "qwen-coder-7b"
```

| Cause | Fix |
|-------|-----|
| Wrong model name in Cursor | Use **`qwen-coder-7b`** exactly |
| Slashes in model name | We added `--served-model-name qwen-coder-7b` for Cursor |
| OpenAI API Key toggle OFF | Turn **ON**, set `sk-not-needed` |
| Using Agent/Composer | Switch to **Ask** mode |
| VM paused | Start instance in JarvisLabs dashboard |

---

## 7. Operations

```bash
# SSH
ssh -o StrictHostKeyChecking=no ubuntu@<your-jarvislabs-ip>

# Logs
cd ~/vllm-cursor-coding-worker && ./scripts/logs.sh

# Stop container (keep cache)
./scripts/down.sh

# Start again
./scripts/up.sh
```

---

## 8. Context length (32k = maximum here)

Three stacked limits:

```
Model native max (32768)  ← we are here
        ↑ capped by
GPU KV cache (L4 24GB)
        ↑ set in
vLLM --max-model-len 32768
```

| Layer | This deploy |
|-------|-------------|
| **vLLM config** | `MAX_MODEL_LEN=32768` |
| **Model** | Qwen2.5-Coder-7B native `max_position_embeddings=32768` |
| **GPU** | L4 24GB bf16 — 32k fits; 128k (YaRN) would likely OOM |

**128k** requires YaRN in model config plus far more VRAM — not recommended on L4 without quantization.

**Cursor Agent** can still exceed 32k with tool/system overhead even at max config.

---

## 9. Phase 2 (benchmarks)

Scripts measure efficiency; **they do not run as a service** and **do not change vLLM config**.

| Script | Impact while running |
|--------|----------------------|
| `scrape_metrics.py` | None (read `/metrics`) |
| `benchmark_*.py` | Brief extra load (~1–2 min); avoid during active Cursor sessions |

```bash
./scripts/run_efficiency_suite.sh
```

See `docs/EFFICIENCY_AND_ROUTING_STORY.md` for measured results and Ask-vs-Agent routing story.

**Use-case example:** `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md` — Ask/Plan benchmark vs GPT-5.5 for assembly instruction document assistant.

---

## 10. Interview one-liner

> Self-hosted Qwen2.5-Coder on vLLM (Docker, JarvisLabs L4) with persistent weight cache, prefix caching, and PagedAttention; OpenAI-compatible API integrated with Cursor; right-sized POC at ~$0.44/hr with documented path to benchmark throughput and TTFT in Phase 2.
