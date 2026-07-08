# Developer Guide — vLLM Cursor Coding Worker (Phase 1)

This document records **what was built**, **how it works**, and **how to deploy** on JarvisLabs (Ubuntu GPU) after local validation on Mac.

**Author:** Preethi Chandrasekaran  
**Phase:** 1 (ship serving + Cursor)  
**Platform:** JarvisLabs GPU VM (Ubuntu) · local dev on Mac (no GPU)

---

## 1. What this project is

A **Docker Compose** stack that runs:

- **vLLM** inference server
- Model: **`Qwen/Qwen2.5-Coder-7B-Instruct`**
- **OpenAI-compatible API** at `/v1/chat/completions`
- Exposed on **host port 6006** for JarvisLabs public HTTPS
- **Persistent HuggingFace cache** so restarts do not re-download ~14GB weights

**No Kubernetes.** No separate webapp. vLLM is the API server.

**Cursor** connects as an HTTP client to the JarvisLabs HTTPS URL.

---

## 2. Repository layout

```
vllm-cursor-coding-worker/
├── README.md                 # Quick start
├── docs/
│   └── DEVELOPER_GUIDE.md    # This file
├── docker-compose.yaml       # vLLM service definition
├── .env.example              # Template configuration
├── .env                      # Local copy (gitignored)
├── requirements.txt          # Python deps for smoke-test / Phase 2
├── .venv/                    # Python venv (gitignored, create locally)
├── data/hf-cache/            # Mac local cache path (JarvisLabs: /data/hf-cache)
├── benchmarks/               # Phase 2 results (empty in Phase 1)
└── scripts/
    ├── check-gpu-host.sh     # Preflight on Ubuntu GPU VM
    ├── prepull-model.sh      # Download model weights to cache volume
    ├── up.sh                 # Prepull + docker compose up + wait healthy
    ├── down.sh               # Stop container (keeps cache)
    ├── logs.sh               # Follow vLLM logs
    ├── smoke-test.sh         # curl health/models/chat
    ├── smoke-test.py         # OpenAI client smoke test
    └── validate-local.sh     # Mac/CI checks without GPU
```

---

## 3. Architecture

```
Cursor (Mac)
    │  HTTPS
    ▼
JarvisLabs proxy (port 6006, TLS)
    ▼
Docker host port 6006 → container :8000
    ▼
vLLM (Uvicorn/FastAPI)
    ├── Continuous batching (default)
    ├── PagedAttention (default)
    ├── Prefix caching (--enable-prefix-caching)
    └── Chunked prefill (--enable-chunked-prefill)
    ▼
NVIDIA GPU
```

**Volume:** `HF_CACHE_PATH` on host → `/root/.cache/huggingface` in container.

**Shared memory:** `shm_size: 2gb` required for vLLM/PyTorch.

---

## 4. Configuration (`.env`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `MODEL_ID` | `Qwen/Qwen2.5-Coder-7B-Instruct` | HuggingFace model |
| `VLLM_IMAGE` | `vllm/vllm-openai:latest` | Pin tag in production |
| `HF_CACHE_PATH` | `/data/hf-cache` (GPU) / `./data/hf-cache` (Mac) | Weight cache |
| `HOST_PORT` | `6006` | JarvisLabs API port |
| `VLLM_URL` | `http://localhost:8000` | Scripts on GPU VM |
| `VLLM_PUBLIC_URL` | empty | JarvisLabs HTTPS URL for smoke-test from laptop |
| `MAX_MODEL_LEN` | `32768` | Native model max (Qwen2.5-Coder-7B); lower if OOM |
| `GPU_MEMORY_UTILIZATION` | `0.90` | KV cache pool size |
| `HF_TOKEN` | optional | Gated models only |

Copy template:

```bash
cp .env.example .env
```

**JarvisLabs:** set `HF_CACHE_PATH=/data/hf-cache` and create the directory:

```bash
sudo mkdir -p /data/hf-cache
sudo chown "$USER:$USER" /data/hf-cache
```

---

## 5. Local development on Mac (no GPU)

### 5.1 What works on Mac

| Check | Command |
|-------|---------|
| Create venv | `python3 -m venv .venv` |
| Install deps | `source .venv/bin/activate && pip install -r requirements.txt` |
| Validate configs/scripts | `./scripts/validate-local.sh` |
| Compose syntax | `docker compose config` (if Docker Desktop running) |

### 5.2 What does NOT work on Mac

- Running vLLM with GPU (Apple Silicon has no CUDA for this stack)
- Full smoke-test against a live model (unless you point `VLLM_PUBLIC_URL` at a remote JarvisLabs server)

### 5.3 Mac validation steps (completed in Phase 1 build)

```bash
cd vllm-cursor-coding-worker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./scripts/validate-local.sh
```

Expected: all structural checks **PASS**, smoke-test **SKIP** (no server).

---

## 6. JarvisLabs GPU deployment (Ubuntu)

### 6.1 When to start paying for GPU

Start the JarvisLabs VM **after** Mac `validate-local.sh` passes. Recommended GPU: **A5000 24GB** or **A6000 48GB**.

### 6.2 VM setup checklist

1. Launch JarvisLabs GPU instance (Ubuntu, PyTorch or plain Ubuntu template).
2. SSH into the VM.
3. Clone or copy this project to the VM.
4. Configure environment:

```bash
cd vllm-cursor-coding-worker
cp .env.example .env
# Ensure: HF_CACHE_PATH=/data/hf-cache
sudo mkdir -p /data/hf-cache
sudo chown "$USER:$USER" /data/hf-cache
```

5. Preflight:

```bash
./scripts/check-gpu-host.sh
```

This verifies `nvidia-smi` and Docker GPU passthrough.

### 6.3 Deploy

```bash
./scripts/up.sh
```

What `up.sh` does:

1. Sources `.env`
2. Runs `prepull-model.sh` (downloads model via `huggingface-cli` in Docker)
3. `docker compose up -d`
4. Waits up to ~15 minutes for healthcheck (first model load is slow)

### 6.4 Get public URL

1. JarvisLabs dashboard → your instance → **API** button  
2. Copy HTTPS URL (port **6006**)
3. Set in `.env` on VM or laptop:

```bash
export VLLM_PUBLIC_URL=https://<your-jarvislabs-api-url>
```

### 6.5 Smoke test

On the GPU VM:

```bash
./scripts/smoke-test.sh
```

From Mac (after setting `VLLM_PUBLIC_URL` in `.env`):

```bash
source .venv/bin/activate
export VLLM_PUBLIC_URL=https://<your-url>
./scripts/smoke-test.sh
python scripts/smoke-test.py
```

### 6.6 Cursor

1. Cursor → Settings → Models  
2. **Override OpenAI Base URL:** `https://<your-url>/v1`  
3. **Model name:** `Qwen/Qwen2.5-Coder-7B-Instruct`  
4. API key: any placeholder if vLLM auth is not enabled  

---

## 7. Operations

| Task | Command |
|------|---------|
| View logs | `./scripts/logs.sh` |
| Stop server | `./scripts/down.sh` |
| Restart (keeps cache) | `./scripts/up.sh` |
| Purge cache | `rm -rf /data/hf-cache/*` then `./scripts/up.sh` |

**Cost tip:** Pause/stop JarvisLabs VM when not coding. Cache on disk survives if you keep the VM disk.

---

## 8. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `nvidia-smi` fails | Wrong instance type; pick GPU template |
| Docker GPU test fails | Install [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) |
| Healthcheck never passes | `./scripts/logs.sh` — often still downloading/loading model; wait 10–15 min first time |
| OOM / CUDA OOM | Lower `MAX_MODEL_LEN` or `GPU_MEMORY_UTILIZATION` in `.env` |
| Cursor cannot connect | Confirm JarvisLabs API URL, HTTPS, port 6006, model name exact match |
| Pre-pull slow | Normal (~14GB); runs once per cache volume |

---

## 9. vLLM efficiency features (Phase 1)

Already enabled in `docker-compose.yaml`:

| Technique | Status |
|-----------|--------|
| Continuous batching | On by default in vLLM |
| PagedAttention | On by default in vLLM |
| Prefix caching | `--enable-prefix-caching` |
| Chunked prefill | `--enable-chunked-prefill` |

**Phase 2** adds benchmark scripts and Prometheus `/metrics` documentation — no engine code required.

---

## 10. Phase 1 build log (what was done)

| Step | Action |
|------|--------|
| 1 | Created project scaffold under `preethi_search/vllm-cursor-coding-worker/` |
| 2 | Added `docker-compose.yaml` with GPU, shm, healthcheck, port 6006 |
| 3 | Added `.env.example` and Mac-local `.env` with `./data/hf-cache` |
| 4 | Implemented scripts: prepull, up, down, logs, smoke-test, validate-local, check-gpu-host |
| 5 | Added `smoke-test.py` (OpenAI client) + `requirements.txt` |
| 6 | Created Python venv and ran `validate-local.sh` on Mac |
| 7 | Documented JarvisLabs GPU path in this guide |

**Not run on Mac (requires GPU):** `up.sh`, live vLLM inference, Cursor end-to-end test.

**Thumbs up for GPU:** Proceed when `validate-local.sh` passes on your Mac.

---

## 11. Phase 2 (benchmarks)

Run after Phase 1 is healthy. **Does not modify or restart vLLM.**

| Script | Purpose |
|--------|---------|
| `scripts/scrape_metrics.py` | Snapshot `/metrics` → `benchmarks/metrics_snapshot.json` |
| `scripts/benchmark_continuous_batching.py` | 5 concurrent requests, measure batching speedup |
| `scripts/benchmark_prefix_caching.py` | Cold vs warm latency with shared system prompt |
| `scripts/run-phase2.sh` | Run all of the above |

```bash
# From Mac: set VLLM_URL or VLLM_PUBLIC_URL in .env to JarvisLabs IP
./scripts/run-phase2.sh
```

See `docs/serving-efficiency.md` for impact on Cursor (none when idle; brief load during benchmarks).

---

## 12. Resume one-liner

> Deployed Qwen2.5-Coder on vLLM with Docker, persistent HF weight cache, prefix caching, and OpenAI-compatible API integrated with Cursor on JarvisLabs GPU; validated configs locally, benchmarked continuous batching and prefix cache in Phase 2.
