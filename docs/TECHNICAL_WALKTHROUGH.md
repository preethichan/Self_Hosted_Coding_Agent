# Technical Walkthrough — How This Was Built

A complete code-level walkthrough of how this self-hosted coding agent was set up, from renting a GPU to having a production-observable vLLM server integrated with Cursor.

---

## Architecture at a Glance

```
Cursor (Mac)
    ↓ HTTPS /v1/chat/completions
JarvisLabs GPU VM (Ubuntu, 1× L4 24GB)
    ↓ port 6006 → 8000
┌─────────────────────────────────────────┐
│  Docker Compose                         │
│                                         │
│  vllm-coder    (:8000)  ← the LLM      │
│  prometheus    (:9090)  ← scrapes /metrics every 15s │
│  grafana       (:3000)  ← dashboard UI │
└─────────────────────────────────────────┘
    ↓ persistent volume
  /data/hf-cache  ← model weights (survive restarts)
```

---

## Step 1: The GPU Host

We use a **JarvisLabs** cloud GPU instance — 1× NVIDIA L4 (24GB VRAM), Ubuntu, at ~$0.44/hr.

### Preflight check (`scripts/check-gpu-host.sh`)

Before anything runs, this script validates the host:
- Docker is installed and the daemon is running
- `nvidia-smi` is available (proves GPU passthrough works)
- The NVIDIA Container Toolkit is installed (Docker can see the GPU)
- Creates the HF cache directory if it doesn't exist

```bash
# The key check — can Docker see the GPU?
docker run --rm --gpus all nvidia/cuda:12.4.0-base-ubuntu22.04 nvidia-smi
```

If this fails, vLLM won't start. Fix the container toolkit first.

---

## Step 2: Configuration (`.env`)

Everything is configured through a single `.env` file (copied from `.env.example`).

| Variable | What It Controls | Default |
|----------|-----------------|---------|
| `MODEL_ID` | Which HuggingFace model to serve | `Qwen/Qwen2.5-Coder-7B-Instruct` |
| `SERVED_MODEL_NAME` | The name Cursor uses in API calls | `qwen-coder-7b` |
| `DTYPE` | Model precision | `bfloat16` |
| `MAX_MODEL_LEN` | Max context window | `32768` |
| `GPU_MEMORY_UTILIZATION` | Fraction of GPU memory for KV cache | `0.90` |
| `HF_CACHE_PATH` | Where model weights are stored on disk | `/data/hf-cache` |
| `HOST_PORT` | Host port mapped to vLLM's container port 8000 | `6006` |
| `VLLM_URL` | Base URL for scripts running on the VM | `http://localhost:6006` |
| `GRAFANA_PORT` | Grafana dashboard port | `3000` |
| `PROMETHEUS_PORT` | Prometheus port | `9090` |

All shell scripts source this file at startup. Python scripts read it via `scripts/_vllm_env.py`:

```python
# scripts/_vllm_env.py — shared config loader
def api_base() -> str:
    return os.environ.get("VLLM_PUBLIC_URL") or os.environ.get("VLLM_URL", "http://localhost:8000")

def metrics_url() -> str:
    return f"{api_base()}/metrics"

def openai_base() -> str:
    return f"{api_base()}/v1"
```

---

## Step 3: Model Download (`scripts/prepull-model.sh`)

Before starting vLLM, we pre-download model weights so the first startup isn't blocked by a multi-GB download inside the container.

The script spins up a throwaway Python container with the same cache volume:

```bash
docker run --rm \
  -v "${HF_CACHE_PATH}:/root/.cache/huggingface" \
  -e HF_TOKEN="${HF_TOKEN}" \
  python:3.11-slim \
  bash -c "pip install huggingface_hub && python -c \"
from huggingface_hub import snapshot_download
snapshot_download('${MODEL_ID}')
\""
```

After this, weights live in `HF_CACHE_PATH` and persist across container restarts.

---

## Step 4: Docker Compose — The Stack (`docker-compose.yaml`)

Three services, one `docker compose up -d`:

### vLLM Service

```yaml
vllm:
  image: vllm/vllm-openai:latest
  container_name: vllm-coder
  ports:
    - "${HOST_PORT:-6006}:8000"
  volumes:
    - ${HF_CACHE_PATH:-./data/hf-cache}:/root/.cache/huggingface
  shm_size: "2gb"
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: 1
            capabilities: [gpu]
```

**Key details:**
- `shm_size: 2gb` — required for PyTorch shared memory; without it, model loading crashes
- GPU reservation — Docker uses the NVIDIA runtime to pass the GPU into the container
- Cache volume — weights downloaded by `prepull-model.sh` are mounted in

### vLLM Command-Line Flags

```yaml
command:
  - --model
  - ${MODEL_ID:-Qwen/Qwen2.5-Coder-7B-Instruct}
  - --served-model-name
  - ${SERVED_MODEL_NAME:-qwen-coder-7b}
  - --dtype
  - bfloat16
  - --max-model-len
  - "32768"
  - --gpu-memory-utilization
  - "0.90"
  - --enable-prefix-caching
  - --enable-chunked-prefill
  - --enable-auto-tool-choice
  - --tool-call-parser
  - hermes
```

**What each efficiency flag does:**

| Flag | Effect |
|------|--------|
| `--enable-prefix-caching` | When multiple requests share the same system prompt prefix, the KV cache for that prefix is computed once and reused. Cursor sends the same system prompt with every request — this makes repeat requests ~1.2× faster and saves GPU compute. |
| `--enable-chunked-prefill` | Long prompts are split into chunks and processed alongside decode steps from other requests. Without this, a single long prompt blocks all other requests until prefill finishes. |
| Continuous batching | Built into vLLM (no flag). Multiple requests are batched together at the iteration level, not the request level. This is why 5 concurrent requests take 5.4s instead of 25.3s (sequential). |
| PagedAttention | Built into vLLM (no flag). KV cache is allocated in pages instead of contiguous blocks — eliminates memory fragmentation and allows serving more concurrent requests. |

### Health Check

```yaml
healthcheck:
  test: ["CMD-SHELL", "curl -sf http://localhost:8000/health || exit 1"]
  interval: 30s
  timeout: 10s
  retries: 10
  start_period: 600s
```

The 600s start period is critical. On first boot, vLLM loads ~14GB of model weights, compiles CUDA graphs, and warms up — this takes 2-5 minutes on an L4. The health check doesn't start failing until after this window.

### Prometheus Service

```yaml
prometheus:
  image: prom/prometheus:latest
  container_name: prometheus
  ports:
    - "${PROMETHEUS_PORT:-9090}:9090"
  volumes:
    - ./observability/prometheus.yml:/etc/prometheus/prometheus.yml:ro
    - prometheus-data:/prometheus
```

Scrape config (`observability/prometheus.yml`):

```yaml
scrape_configs:
  - job_name: vllm
    metrics_path: /metrics
    static_configs:
      - targets: ["vllm-coder:8000"]
```

Prometheus scrapes vLLM's built-in `/metrics` endpoint every 15 seconds. Uses the Docker network name `vllm-coder` (the container name) to reach it.

### Grafana Service

```yaml
grafana:
  image: grafana/grafana:latest
  container_name: grafana
  ports:
    - "${GRAFANA_PORT:-3000}:3000"
  volumes:
    - ./observability/grafana/provisioning:/etc/grafana/provisioning:ro
    - ./observability/grafana/dashboards:/var/lib/grafana/dashboards:ro
    - grafana-data:/var/lib/grafana
  environment:
    GF_SECURITY_ADMIN_USER: ${GRAFANA_ADMIN_USER:-admin}
    GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:-admin}
    GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH: /var/lib/grafana/dashboards/vllm.json
```

**Auto-provisioning:** Grafana reads provisioning YAML files on startup:
- `provisioning/datasources/prometheus.yml` — connects to Prometheus
- `provisioning/dashboards/default.yml` — loads dashboard JSON from disk
- `dashboards/vllm.json` — the pre-built 9-panel dashboard

No manual setup needed. Open `http://<host>:3000`, log in with admin/admin, and the dashboard is already there.

---

## Step 5: Startup Flow (`scripts/up.sh`)

The orchestration script that ties it all together:

```
1. Source .env
2. Check Docker is running
3. Check nvidia-smi (warns if missing)
4. Run prepull-model.sh (download weights if not cached)
5. docker compose up -d
6. Poll health every 15s, up to 60 attempts (~15 minutes)
7. Print success + next steps
```

The health polling loop:

```bash
for i in $(seq 1 "$TRIES"); do
  STATUS="$(docker inspect -f '{{.State.Health.Status}}' vllm-coder)"
  if [[ "$STATUS" == "healthy" ]]; then
    echo "==> vLLM is healthy."
    exit 0
  fi
  sleep 15
done
```

---

## Step 6: Verification (`scripts/smoke-test.sh`)

After `up.sh` succeeds, the smoke test hits three endpoints:

```bash
# 1. Health
curl -sf "${URL}/health"

# 2. Model listing
curl -sf "${URL}/v1/models"

# 3. Actual chat completion
curl -sf "${URL}/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen-coder-7b","messages":[{"role":"user","content":"Hello"}],"max_tokens":32}'
```

If all three pass, the server is ready for Cursor.

---

## Step 7: Cursor Integration

In Cursor IDE:

1. **Settings → Models → Override OpenAI Base URL:** `http://<vm-ip>:6006/v1`
2. **Model name:** `qwen-coder-7b`
3. **Use Ask mode** — custom endpoints work best there

Cursor sends standard OpenAI-compatible requests. vLLM serves them identically to the OpenAI API.

---

## Step 8: Observability — The Grafana Dashboard

### The Metrics That Matter

vLLM exposes dozens of Prometheus metrics. We chose 9 that answer three operational questions:

**Are users waiting too long?**
- `vllm:time_to_first_token_seconds` — p50, p95, p99
- `vllm:e2e_request_latency_seconds` — p50, p95, p99
- `vllm:request_success_total` — `rate()` for requests/sec

**Is the server about to fall over?**
- `vllm:num_requests_running` — concurrent requests being processed
- `vllm:num_requests_waiting` — queue depth (should be 0)
- `vllm:kv_cache_usage_perc` — memory pressure (red above 0.9)

**Is the efficiency config working?**
- `vllm:prefix_cache_hits_total` / `vllm:prefix_cache_queries_total` — hit rate
- `vllm:prompt_tokens_total` + `vllm:generation_tokens_total` — throughput
- `vllm:num_preemptions_total` — KV cache evictions (should be 0)

### Dashboard Layout

```
Row 1: Request Performance
  [TTFT p50/p95/p99]  [E2E Latency p50/p95/p99]  [Requests/sec]

Row 2: Queue & Capacity
  [Running (gauge)]  [Waiting (gauge)]  [KV Cache % (gauge)]

Row 3: Efficiency
  [Prefix Cache Hit Rate]  [Token Throughput]  [Preemptions (stat)]
```

Example PromQL queries used:

```promql
# TTFT p95
histogram_quantile(0.95, sum(rate(vllm:time_to_first_token_seconds_bucket[1m])) by (le))

# Prefix cache hit rate
sum(rate(vllm:prefix_cache_hits_total[5m]))
  / clamp_min(sum(rate(vllm:prefix_cache_queries_total[5m])), 1)

# Token throughput
sum(rate(vllm:generation_tokens_total[1m]))
```

### Load Testing the Dashboard (`scripts/dashboard_demo.py`)

A 4-phase load test that populates every panel:

| Phase | What | Why |
|-------|------|-----|
| 1 | 10 concurrent quick requests | Shows requests/sec spike |
| 2 | 4 sequential coding tasks (200→600 tokens) | Shows TTFT + latency spread |
| 3 | 8 concurrent requests, same system prompt | Shows prefix cache hit rate climbing |
| 4 | 8 concurrent heavy requests (500 tokens each) | Shows queue depth + KV cache pressure |

---

## Step 9: Benchmarks — Proving the Efficiency Claims

### Phase 2: Serving Efficiency

Run with: `./scripts/run_efficiency_suite.sh`

| Script | Measures | Key Finding |
|--------|----------|-------------|
| `benchmark_continuous_batching.py` | 5 concurrent vs sequential | 4.67× faster (5.4s vs 25.3s) |
| `benchmark_prefix_caching.py` | Cold vs warm latency, same system prompt | Up to 97% cache hit rate |
| `benchmark_kv_cache.py` | Memory pressure under concurrent load | 11.6% peak usage — lots of headroom |
| `benchmark_ask_workload.py` | 8 real Ask/Plan prompts | ~72 tokens/sec sustained |
| `scrape_metrics.py` | Prometheus metric snapshot | Ground truth for dashboard data |

All results write to `benchmarks/*.json`. The report generator (`generate_efficiency_report.py`) reads them and produces the efficiency scorecard.

### Phase 3: Quality vs Frontier

Run with: `./scripts/run_routing_quality_suite.sh` (requires `OPENAI_API_KEY` in `.env`)

Two benchmarks compare self-hosted output quality against GPT-5.5:

**Assembly Docs Benchmark** (`benchmark_assembly_docs_use_case.py`):
- Pins `benchmarks/fixtures/assembly_pdf_chunker.py` as context
- Sends 6 code-grounded prompts to both self-hosted and frontier
- An LLM judge (GPT-5.5) scores both on a 5-criterion rubric (max 25)
- Quality gate: `self_hosted_score / frontier_score >= 0.85`

**Test Plan Benchmark** (`benchmark_test_plan_use_case.py`):
- Pins `benchmarks/fixtures/work_order_allocator.py` as context
- 10-turn multi-turn conversation building a test plan
- Extracts generated pytest code and runs it with `pytest --cov`
- Quality gate: `coverage_ratio >= 0.80` AND `pass_rate >= 0.80`

Results feed the routing table:
- **Self-hosted:** explain code, trace bugs, list risks, draft plans (~78% of frontier)
- **Frontier:** architectural comparisons, code that must execute

---

## Step 10: Mac/CI Validation (`scripts/validate-local.sh`)

For development on Mac without a GPU:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./scripts/validate-local.sh
```

Validates file existence, shell syntax, compose config, and Python imports. vLLM itself will **not** run without an NVIDIA GPU.

---

## File Map

```
.
├── .env.example                  # Configuration template
├── docker-compose.yaml           # vLLM + Prometheus + Grafana
├── requirements.txt              # Python deps
│
├── scripts/
│   ├── up.sh                     # Deploy: prepull + compose up + health wait
│   ├── down.sh                   # Tear down (preserves cache)
│   ├── logs.sh                   # Tail vLLM logs
│   ├── check-gpu-host.sh         # Preflight GPU validation
│   ├── prepull-model.sh          # Download model weights
│   ├── smoke-test.sh / .py       # Post-deploy verification
│   ├── validate-local.sh         # Mac/CI structural checks
│   │
│   ├── _vllm_env.py              # Shared: .env loader, URL helpers
│   ├── _metrics.py               # Shared: Prometheus parser
│   ├── _benchmark_chat.py        # Shared: chat helpers (vLLM + frontier)
│   ├── _quality_judge.py         # Shared: LLM-judge rubric scoring
│   ├── _extract_code.py          # Shared: extract Python from responses
│   │
│   ├── benchmark_*.py            # Phase 2 + 3 benchmark scripts
│   ├── generate_*_report.py      # Report generators (JSON → Markdown)
│   ├── scrape_metrics.py         # Prometheus snapshot
│   ├── score_test_plan_coverage.py # pytest --cov runner
│   ├── dashboard_demo.py         # Load test for Grafana
│   └── run_*.sh                  # Orchestrator scripts
│
├── observability/
│   ├── prometheus.yml            # Scrape config
│   └── grafana/
│       ├── dashboards/vllm.json  # Pre-built 9-panel dashboard
│       └── provisioning/         # Auto-config datasource + dashboard provider
│
├── benchmarks/
│   ├── fixtures/                 # Pinned source code for quality benchmarks
│   ├── README.md                 # Output index
│   └── *.json                    # Generated results (gitignored)
│
├── docs/                         # Articles, guides, LinkedIn/Medium posts
└── assets/                       # Screenshots for README
```

---

## Summary

| Step | What Happens | Time |
|------|-------------|------|
| 1 | Rent GPU, run `check-gpu-host.sh` | 5 min |
| 2 | Copy `.env.example` → `.env`, set `HF_CACHE_PATH` | 1 min |
| 3 | `./scripts/up.sh` (prepull + compose + health wait) | 5-10 min |
| 4 | `./scripts/smoke-test.sh` | 30 sec |
| 5 | Point Cursor at `http://<ip>:6006/v1` | 1 min |
| 6 | Open Grafana at `http://<ip>:3000` | 0 min (auto-provisioned) |
| 7 | Run `./scripts/run_efficiency_suite.sh` | ~10 min |
| 8 | Run `./scripts/run_routing_quality_suite.sh` | ~20 min |

From zero to a production-observable, benchmarked, Cursor-integrated coding LLM in under an hour.

---

**Author:** Preethi Chandrasekaran
