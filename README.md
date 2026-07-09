# Self-Hosted Coding Agent

Self-hosted **Qwen2.5-Coder-7B** on **vLLM** (Docker) for everyday coding, QA, and testing work, integrated with **Cursor** via OpenAI-compatible API.

4.67× faster under concurrent load · 97% prefix cache hit rate · ~7× cheaper per prompt than frontier · production observability built in.

## Screenshots

### GPU Instance (JarvisLabs L4)
![JarvisLabs GPU Instance](assets/jarvislabs-gpu-instance.png)

### vLLM Health Check
![vLLM Health Check](assets/vllm-health-check.png)

### Cursor Integration
![Cursor Integration](assets/cursor-integration.png)

### Grafana Observability Dashboard
![Grafana Dashboard](assets/grafana-dashboard.png)

## What's Here

- **Phase 1:** Deploy on JarvisLabs GPU VM, persistent model cache, Cursor integration
- **Phase 2:** `./scripts/run_efficiency_suite.sh` — serving-efficiency benchmarks + `docs/EFFICIENCY_AND_ROUTING_STORY.md`
- **Phase 3:** `./scripts/run_routing_quality_suite.sh` — routing-quality benchmarks (pinned-code rubric + pytest coverage) + `docs/ROUTING_QUALITY.md`
- **Observability:** Prometheus + Grafana dashboard — `observability/`
- **Posts (Part 1):** `docs/MEDIUM_POST_PART1_DEPLOYMENT.md` · `docs/LINKEDIN_POST_PART1_DEPLOYMENT.md`
- **Posts (Part 2):** `docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md` · `docs/LINKEDIN_POST_PART2_ROUTING_QUALITY.md`
- **Posts (Part 3):** `docs/LINKEDIN_POST_PART3_OBSERVABILITY.md`

## Quick start (JarvisLabs Ubuntu GPU)

```bash
git clone <repo> && cd vllm-cursor-coding-worker
cp .env.example .env
# Edit .env: HF_CACHE_PATH=/data/hf-cache

./scripts/check-gpu-host.sh
./scripts/up.sh
# Copy HTTPS URL from JarvisLabs dashboard (port 6006)
./scripts/smoke-test.sh
```

## Cursor setup

1. JarvisLabs dashboard → **API** button → copy HTTPS URL
2. Cursor → Settings → Models
3. Override OpenAI Base URL: `https://<your-url>/v1`
4. Model: `Qwen/Qwen2.5-Coder-7B-Instruct`

## Mac (no GPU)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./scripts/validate-local.sh
```

vLLM will **not** run on Mac without GPU. Local validation checks configs and scripts only.

## Documentation

See **[docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md)** for full setup, architecture, and JarvisLabs steps.

See **[docs/ROUTING_QUALITY.md](docs/ROUTING_QUALITY.md)** for the quality-aware routing table
(numeric gates backed by an LLM-judge rubric and objective pytest coverage, not just task-type
heuristics) and the prefix-cache evidence-tier breakdown (T1 synthetic / T2 measured pinned-code
/ T3 extrapolated).

## vLLM efficiency flags (enabled by default in compose)

| Feature | How |
|---------|-----|
| Continuous batching | Built into vLLM (no flag) |
| PagedAttention | Built into vLLM (no flag) |
| Prefix caching | `--enable-prefix-caching` |
| Chunked prefill | `--enable-chunked-prefill` |

## Stop / logs

```bash
./scripts/logs.sh
./scripts/down.sh
```
