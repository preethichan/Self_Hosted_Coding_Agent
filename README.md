# Self-Hosted Coding Agent

Self-hosted **Qwen2.5-Coder-7B** on **vLLM** (Docker) for everyday coding, QA, and testing work, integrated with **Cursor** via an OpenAI-compatible API.

**Read the full writeup:** [`docs/MEDIUM_POST_PART1_DEPLOYMENT.md`](docs/MEDIUM_POST_PART1_DEPLOYMENT.md) — measured results: 4.67× throughput under concurrent load, ~7× lower marginal cost per request vs. a frontier API, all on a single L4 GPU.

## What's here

| Path | Purpose |
|------|---------|
| `docker-compose.yaml` | vLLM serving container (continuous batching, prefix caching, chunked prefill) |
| `.env.example` | Config template — copy to `.env` and fill in your values |
| `scripts/` | Deploy, health-check, and validation scripts |
| `docs/HOSTING_AND_EFFICIENCY.md` | Full deployment guide, architecture, Cursor configuration, troubleshooting |
| `docs/MEDIUM_POST_PART1_DEPLOYMENT.md` | Published article: the efficiency scorecard and how each number was measured |

## Quick start (Ubuntu GPU host, e.g. JarvisLabs)

```bash
git clone https://github.com/preethichan/Self_Hosted_Coding_Agent.git
cd Self_Hosted_Coding_Agent
cp .env.example .env
# Edit .env: set HF_CACHE_PATH and any model/GPU overrides

./scripts/check-gpu-host.sh
./scripts/up.sh
./scripts/smoke-test.sh
```

## Mac / no GPU

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./scripts/validate-local.sh
```

vLLM itself won't run without an NVIDIA GPU; this only validates configs and scripts.

## Cursor setup

1. Copy your server's public API URL (e.g. from the JarvisLabs dashboard).
2. Cursor → Settings → Models → Override OpenAI Base URL → `http://<your-server>:6006/v1`.
3. Model name: `qwen-coder-7b`.
4. Use **Ask** mode — custom OpenAI-compatible endpoints work best there, not Agent/Composer.

See [`docs/HOSTING_AND_EFFICIENCY.md`](docs/HOSTING_AND_EFFICIENCY.md) for full details, architecture diagram, and troubleshooting.

## Stop / logs

```bash
./scripts/logs.sh
./scripts/down.sh
```

---

**Author:** Preethi Chandrasekaran
