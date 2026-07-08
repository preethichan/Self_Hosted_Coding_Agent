# LinkedIn Post (Part 1 of 2) — Efficiently Self-Hosting a Coding Model for Everyday Coding, QA & Testing Work

**Status:** Draft — review numbers before publishing
**Medium article:** See `docs/MEDIUM_POST_PART1_DEPLOYMENT.md`
**Part 2 (routing decisions vs. frontier):** `docs/LINKEDIN_POST_PART2_ROUTING_QUALITY.md`

---

## Post (copy below the line)

---

Not every coding task needs a frontier model. Explaining a function, listing edge cases, drafting a quick test, reviewing a small snippet — the small, everyday coding, QA, and testing work that fills most of a working day — doesn't need a ten-lane toll highway. It needs a well-paved regular road: cheap to keep open, fast enough for the volume actually on it.

So I self-hosted a coding LLM instead of routing all of that everyday work through a frontier API — not because it beats GPT-5.5 head-to-head (it doesn't), but because most of that small, repetitive work doesn't require it. Here's what building that road measured.

**What I deployed**

**Qwen2.5-Coder-7B**, served by **vLLM**, on a single GPU (~$0.44/hr) — OpenAI-compatible API, wired into Cursor's Ask mode. Production serving optimizations on: continuous batching, prefix caching, paged memory management.

**The efficiency scorecard (measured, not projected)**

📊 **4.67×** faster under concurrent load (5 requests: 5.4s vs. 25.3s sequential)
📊 **1.21×** faster on repeated real code context, up to **97%** cache hit rate in a working session
📊 **11.6%** peak memory utilization under concurrent long-context load — real headroom left
📊 **~72 tokens/sec** sustained throughput
📊 **~7× cheaper** marginal cost per prompt vs. frontier-equivalent token pricing (~$0.018 vs ~$0.126)

**Why it matters**

High-volume, repeated-context work — the kind of prompting you do all day in Ask/Plan mode — is exactly where these numbers compound. Batching means parallel requests don't multiply wait time. Prefix caching means re-asking about the same file isn't a repeated tax. And the memory headroom means this scales before it needs a bigger GPU.

**What this does NOT prove**

❌ That the model's answers are actually good enough to trust with real planning work — that's a completely different question from "is it fast and cheap?"

**What's next**

Part 2: which trips actually need the toll highway (frontier), and which ones the regular road handles just fine? I put this model head-to-head against GPT-5.5 on real code-grounded planning tasks, scored the outputs objectively, and worked out exactly which kinds of Ask/Plan work are worth routing here for the savings above — and which still need frontier.

---

📄 **Full scorecard write-up** → `docs/MEDIUM_POST_PART1_DEPLOYMENT.md`

🔗 Part 2 — quality vs. frontier, and the routing verdict → coming next

#LLM #vLLM #MLOps #AIEngineering #CloudComputing #DeveloperTools #SelfHosted

---

## Publishing notes

- Add Part 2's link once that post is live.
- Optional: turn the 5-bullet scorecard into a carousel slide.

---

## Character count

~1,500 characters (LinkedIn allows 3,000; trim hashtags if needed).
