# LinkedIn Post (Part 3 of 3) — Visual Observability for Your Self-Hosted Coding LLM

**Status:** Draft — review before publishing
**Part 1 (deployment + efficiency scorecard):** `docs/LINKEDIN_POST_PART1_DEPLOYMENT.md`
**Part 2 (routing decisions vs. frontier):** `docs/LINKEDIN_POST_PART2_ROUTING_QUALITY.md`

---

## Post (copy below the line)

---

Parts 1 and 2 built the road and decided which traffic belongs on it. But you can't run infrastructure you can't see. So I added real-time observability to the self-hosted coding LLM — zero custom code, three containers, one dashboard.

**The stack**

Prometheus scrapes vLLM's built-in /metrics endpoint every 15 seconds. Grafana reads Prometheus and renders a pre-built dashboard. That's it — no agents, no exporters, no SaaS billing surprises. Added to the existing docker-compose in about 20 lines of YAML.

**What the dashboard shows (9 panels, 3 rows)**

📊 **Request Performance**
→ Time to First Token: p50 ~50ms, p95 ~180ms, p99 ~250ms under burst load on an L4 GPU
→ E2E Latency: ranges from ~5s (quick answers) to ~35s (600-token generations) — the spread tells you exactly what your users feel
→ Requests/sec: live throughput with visible burst patterns

📊 **Queue & Capacity**
→ Running and Waiting request gauges — if Waiting is ever sustained above zero, you're overloaded
→ KV Cache usage — stays well under 90% even with 8 concurrent heavy requests; zero preemptions

📊 **Efficiency**
→ Prefix cache hit rate: climbed to ~40% in a short test, and in real Cursor sessions with repeated system prompts, this compounds much higher
→ Token throughput: peaked at ~150 prompt tok/s, ~120 gen tok/s during burst
→ Preemptions: 0 — the KV cache never had to evict a request

**Why these specific metrics**

I didn't scrape everything vLLM exposes. I picked the metrics that answer three operational questions:

1. Are my users waiting too long? → TTFT + E2E latency percentiles
2. Is the server about to fall over? → Queue depth + KV cache pressure
3. Is my efficiency config actually working? → Prefix cache hit rate + preemption count

Everything else is noise for a single-GPU coding worker.

**The cost of observability**

Prometheus + Grafana add ~100MB RAM total. No GPU impact. No network egress costs. The dashboard auto-refreshes every 10 seconds, and the data survives container restarts via Docker volumes.

**Bottom line:** if you're self-hosting an LLM and your monitoring is "check docker logs," you're flying blind. Three containers and one dashboard give you production-grade visibility — for free.

---

📄 **Part 1 — Deployment + efficiency scorecard** → [link]
📄 **Part 2 — Quality vs. frontier + routing table** → [link]
📊 **Dashboard screenshot** → [attach to post]

#LLM #vLLM #MLOps #AIEngineering #Observability #Prometheus #Grafana #DeveloperTools #SelfHosted #BuildInPublic

---

## Publishing notes

- Attach the Grafana dashboard screenshot to the post — it's the visual hook.
- Replace [link] placeholders with actual Part 1 and Part 2 URLs after publishing.
- Post a few days after Part 2 as the trilogy closer.

---

## Character count

~2,200 characters (LinkedIn allows 3,000; trim hashtags if needed).
