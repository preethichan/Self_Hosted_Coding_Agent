# Medium Article (Part 1 of 2): Efficiently Self-Hosting a Coding Model for Everyday Coding, QA and Testing Work

**Subtitle:** Deploying Qwen2.5-Coder-7B on vLLM to handle small, everyday coding, QA, and testing tasks at a fraction of the cost, measured and proven
**Author:** Preethi Chandrasekaran
**Part 2 (routing decisions vs. frontier):** `docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md`
**LinkedIn version:** `docs/LINKEDIN_POST_PART1_DEPLOYMENT.md`
**Code:** [github.com/preethichan/Self_Hosted_Coding_Agent](https://github.com/preethichan/Self_Hosted_Coding_Agent)

---

## Suggested Medium title

**Efficiently Self-Hosting a Coding Model: Handling Everyday Coding, QA and Testing Work at a Fraction of the Cost**

---

## Article body (publish-ready)

**Code:** [github.com/preethichan/Self_Hosted_Coding_Agent](https://github.com/preethichan/Self_Hosted_Coding_Agent)

### The one-line summary

Not every coding task needs a frontier model. Explaining a function, listing edge cases, answering "why does this fail," drafting a quick test, and reviewing a small snippet make up most of a working day, and none of that needs a ten-lane toll highway to get done. It needs a well-paved regular road: cheap to keep open, fast enough for the volume actually on it, with the toll highway saved for the trips that genuinely need it.

So I deployed a coding-focused LLM on my own GPU instead of routing all of that everyday work through a frontier API, and built it to handle real volume efficiently. Not because it can out-think a frontier model (it can't, and this project doesn't pretend otherwise), but because most of that small, repetitive coding, QA, and test work doesn't require one.

Here's what building that road actually bought me: a **4.67× throughput gain** under concurrent load, a **roughly 7× lower marginal cost per request**, and headroom to spare on memory, all with production-grade serving, not a weekend experiment.

This post is the scorecard for what I built. **Part 2** asks the harder question: which requests genuinely need a frontier model, and which ones this setup handles just as well, for a fraction of the cost? Short answer: it depends on the task; full breakdown in Part 2.

---

### What I deployed

| | |
|---|---|
| **Model** | Qwen2.5-Coder-7B-Instruct |
| **Serving engine** | vLLM, Docker-based, production serving optimizations enabled (continuous batching, prefix caching, paged memory management) |
| **Hardware** | 1× NVIDIA L4 GPU (24GB), JarvisLabs cloud, **roughly $0.44 per hour** |
| **API** | OpenAI-compatible endpoint that drops straight into any OpenAI client, including Cursor |
| **Integration** | Wired into **Cursor's Ask mode** for daily planning and explain work |

No Kubernetes cluster, no custom inference code, no always-on fleet. One right-sized GPU, serving one model, with the optimizations you'd actually want in production.

---

### The efficiency scorecard

Everything below is a **measured** number from scripted, reproducible benchmark runs against the live deployment, not a vendor claim.

| Metric | Result | What it means |
|---|---|---|
| **Concurrent request speedup** | **4.67×** faster than sequential | 5 requests in 5.4s instead of 25.3s summed; the GPU stays busy instead of processing one at a time |
| **Repeated-context speedup** | **1.21×** faster on real pinned code and **1.3×** on a synthetic prefix | Re-asking questions about the same file skips redundant computation |
| **Cache reuse rate** | **about 49% to 97%** hit rate depending on session pattern | Most of a working session's shared context is served from cache, not recomputed |
| **Memory headroom under load** | **11.6%** peak utilization | Three concurrent long-context requests, comfortably inside budget, with no memory pressure at this scale |
| **Throughput** | **about 72 completion tokens per second** | Sustained generation speed under concurrent load |
| **Marginal cost per Ask prompt** | **about $0.018** (GPU) vs. **about $0.126** (GPT-5.5-equivalent token pricing) | **roughly 7× cheaper** per prompt at the same token volume, once the GPU is already running |
| **GPU cost floor** | **roughly $0.44 per hour** | The only fixed cost, with no per-token billing on top of it |

---

### How each number was measured, and why you can trust it

A scorecard is only useful if you can see the test behind each line. Here's exactly how each number above was produced, why the test isolates what it claims to, and the takeaway if you're deciding whether this is relevant to your own workload.

| Metric | How it was tested | Why the number is trustworthy | What it means for you |
|---|---|---|---|
| **Concurrent request speedup (4.67×)** | Sent 5 identical coding requests to the server *at the same time*, timed how long until all 5 finished. Then sent the exact same 5 requests one at a time and added up their individual times. | Same prompts, same model, same hardware in both runs; the only thing that changed was whether requests overlapped. That isolates the scheduling benefit itself, not a difference in workload. | If several people (or automated jobs) use this model at once, for example parallel code reviews or batch test runs, they finish in about a fifth of the time one-at-a-time processing would take, with no extra hardware. |
| **Repeated-context speedup (1.21× and 1.3×)** | Sent a request containing a shared block of text (a real 1.4K-token code file, and separately a synthetic 2K-token block) as a "cold" first look, then sent a follow-up request reusing that identical block as a "warm" second look. Compared the two latencies. | Identical shared text in both requests, same model, server never restarted in between; this isolates only the effect of whether the server had seen this exact text before. | Every follow-up question about a file you've already shared doesn't cost you a full re-read; the more you reuse the same pinned context in a session, the more this compounds. |
| **Cache reuse rate (about 49% to 97%)** | Read directly from vLLM's own live metrics endpoint (the engine's internal accounting of cache hits vs. misses) after running a synthetic session (49%) and after running a realistic multi-prompt session on real pinned code (97%). | This isn't a number calculated after the fact; it's the serving engine's own built-in instrumentation, the same figure you'd monitor in a real production deployment. | Confirms the repeated-context savings aren't a one-off lucky test: across a realistic working session, the large majority of shared context is served from cache automatically, with zero extra engineering effort per request. |
| **Memory headroom under load (11.6% peak)** | Sent three concurrent requests, each carrying a long, document-sized context (simulating multiple people pasting large files at once), and sampled the server's memory pool usage during and after. | Read directly from the server's own memory accounting during an actual concurrent-load test (not estimated), and confirmed it dropped back to idle afterward, with no leak or runaway growth. | Tells you how much more load this exact GPU can absorb before needing an upgrade. At 11.6% peak, there's roughly 8 times more headroom before this hardware becomes the bottleneck. |
| **Throughput (about 72 tokens per second)** | From the same concurrent-batching test above: totaled the output tokens generated across all 5 requests and divided by the wall-clock time to completion. | Standard, universally used throughput definition (tokens produced divided by time), computed from the same run as the batching test, not a separate, cherry-picked measurement. | Gives you a concrete number for capacity planning: roughly how many typical responses (a few hundred tokens each) this one GPU can produce per minute under real concurrent load. |
| **Marginal cost per prompt (about $0.018 vs. about $0.126)** | Took the GPU's real hourly rental rate and the actual measured latency and token counts from this benchmark run to derive a per-prompt GPU cost, then compared it to what the same token counts would cost at GPT-5.5's published API rates. | Built from real, measured token counts and real, measured request timing from this specific run, not rounded assumptions plugged into a spreadsheet. | This is the number that scales your budget conversation: at roughly 7× lower cost per prompt, the savings compound directly with how much Ask and Plan volume you actually run. |
| **GPU cost floor (roughly $0.44 per hour)** | Direct quote from the cloud provider's (JarvisLabs) published on-demand hourly pricing for the exact GPU instance type used. | Public, published pricing, not an internal estimate or a promotional rate. | A known, fixed, predictable cost ceiling with no surprise per-token overage: the number to plug into any monthly budget model. |

---

### Why this matters, in plain business terms

- **Volume work gets cheaper, not slower.** Batching means running 5, 10, or 20 planning prompts in parallel doesn't multiply your wait time; it barely moves it.
- **Repeated context stops being a tax.** Every time you re-ask about the same pinned file or design doc, you're not paying (in time or token cost) to re-read it from scratch.
- **The hardware isn't the bottleneck yet.** An 11.6% memory peak under real concurrent load means this setup has significant headroom before it needs a bigger GPU.
- **The per-prompt economics are stark.** At roughly 7× lower marginal cost per prompt, high-volume Ask and Plan work is the textbook case for where self-hosting pays for itself fastest, *if* the GPU is already running for other work.

---

### What this scorecard proves, and what it doesn't

**Proves:** the serving infrastructure performs. These are real, reproducible efficiency and cost numbers on live hardware, not projections.

**Doesn't prove:** that the model's *answers* are good enough to trust with real planning and architecture work. Cost and speed are one axis. Quality is a completely separate one, and conflating them is exactly the mistake that led to a weaker version of this project earlier on.

**Part 2** puts the self-hosted model head-to-head against a frontier model (GPT-5.5) on real code-grounded planning tasks, scores the outputs objectively (LLM-judge rubric plus pytest coverage, not a gut feel), and lays out exactly which kinds of Ask and Plan work are worth routing to self-hosted for the cost savings above, and which ones still need frontier.

---

### Reproduce it yourself

**Project:** [github.com/preethichan/Self_Hosted_Coding_Agent](https://github.com/preethichan/Self_Hosted_Coding_Agent)

```bash
git clone https://github.com/preethichan/Self_Hosted_Coding_Agent.git
cd Self_Hosted_Coding_Agent
cp .env.example .env
./scripts/up.sh
./scripts/smoke-test.sh

./scripts/run_efficiency_suite.sh   # batching, prefix cache, KV cache, cost report
```

| Doc | Purpose |
|-----|---------|
| [HOSTING_AND_EFFICIENCY.md](https://github.com/preethichan/Self_Hosted_Coding_Agent/blob/main/docs/HOSTING_AND_EFFICIENCY.md) | Full deployment steps, Cursor config, troubleshooting |
| [EFFICIENCY_AND_ROUTING_STORY.md](https://github.com/preethichan/Self_Hosted_Coding_Agent/blob/main/docs/EFFICIENCY_AND_ROUTING_STORY.md) | Serving-efficiency numbers and cost model in detail |

---

### Closing thought

Self-hosting an LLM isn't a hobby project when you bring production serving techniques to it: it's infrastructure with a real cost and performance profile you can measure and defend. This scorecard is that profile.

Whether it's the right choice for a given task depends on one more thing this post deliberately doesn't answer: is the output good enough? That's Part 2.

---

**About the author:** Preethi Chandrasekaran, cloud and AI solutions focus (AWS Solutions Architect, Automotive and Manufacturing). Building hands-on projects with measured outcomes, not buzzwords.

---

## STOP: END OF PUBLISHABLE CONTENT. Everything below this line is internal only and must NOT be copied into Medium.

## Medium publishing checklist

- [ ] Add 1 scorecard graphic summarizing the 7 metrics above (good candidate for a carousel-style visual)
- [ ] Link Part 2 at the top and bottom
- [ ] Link GitHub repo or portfolio page
- [ ] Tag: Artificial Intelligence, Machine Learning, Cloud Computing, Developer Tools, LLM

---

## Claims accuracy reference (internal use only, do not publish verbatim)

**What this table is:** a fact-check appendix for whoever hits "Publish," not a citation list for readers. Each "Source" cell is a **repo-relative file path**: a raw JSON benchmark output file that lives in this project's `vllm-cursor-coding-worker/benchmarks/` folder. A Medium reader has no access to these files and no reason to see a filename like `continuous_batching_results.json`; that's exactly why this whole table sits below the "STOP" marker above and is excluded when you copy the article into Medium.

Before publishing: open each JSON file below and confirm the number in the article body still matches it (benchmarks may have been re-run since this doc was written).

| Claim in article | Source (path relative to repo root) | Valid? |
|---|---|---|
| 4.67× continuous batching speedup | `benchmarks/continuous_batching_results.json` | Confirmed |
| about 72 completion tokens per second during batching test | `benchmarks/continuous_batching_results.json` | Confirmed |
| 1.3× prefix cache (synthetic 2K-token prefix), about 49% hit rate | `benchmarks/prefix_caching_results.json` | Confirmed |
| 1.21× prefix cache (real pinned chunker fixture) | `benchmarks/assembly_docs_use_case_results.json`, `vllm_efficiency` field | Confirmed, measured live |
| 97.4% Prometheus prefix hit rate (post-benchmark session) | `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md` section 5 | Confirmed |
| 11.6% KV cache peak | `benchmarks/kv_cache_results.json` | Confirmed |
| about $0.018 marginal GPU cost per Ask prompt vs. about $0.126 GPT-5.5-equivalent (roughly 7×) | `benchmarks/assembly_docs_use_case_results.json`, cost fields | Confirmed, measured live |
| $0.44 per hour GPU (JarvisLabs L4) | JarvisLabs dashboard pricing | Confirmed |

**If you want reader-facing sourcing in the actual article:** don't paste filenames. The "Reproduce it yourself" section in the Article body above already does this the reader-friendly way, by linking the public scripts a reader could run themselves to regenerate every number.
