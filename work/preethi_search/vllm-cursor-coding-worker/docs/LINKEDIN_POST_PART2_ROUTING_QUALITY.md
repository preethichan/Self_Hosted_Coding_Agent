# LinkedIn Post (Part 2 of 2) — Where Self-Hosted Actually Holds Up vs. Frontier

**Status:** Draft — review numbers before publishing
**Medium article:** See `docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md`
**Part 1 (deployment + efficiency scorecard):** `docs/LINKEDIN_POST_PART1_DEPLOYMENT.md`

---

## Post (copy below the line)

---

Part 1 made the case that self-hosting is a well-built regular road, not a ten-lane toll highway — ~7× cheaper per prompt than frontier, 4.67× faster under load. It's impossible for a 7B self-hosted model to out-reason a frontier model across the board, and this post doesn't pretend otherwise. The real question was always: which requests actually need the toll highway, and which ones the regular road gets you to just fine? So I benchmarked the actual output, task by task, against GPT-5.5.

**The one-number answer would be misleading**

Blended across 6 code-grounded planning prompts, self-hosted scored 71% of frontier's quality — below the 85% bar for a blanket "route here" call. But that single number hides the real signal.

**Breaking it down by task type:**

✅ Explaining what pinned code does, tracing a bug through it, listing risks, drafting a POC plan → self-hosted lands **67–86%** of frontier's score (avg ~78% excluding one outlier)

❌ Comparing two unfamiliar architectural options and recommending one → self-hosted drops to **42%** — a real reasoning gap, not noise

❌ Generating tests meant to actually run → self-hosted hit 89% line coverage (looked fine!) but only **19%** of its own generated tests actually passed (3 of 16), vs. frontier's 100% (58/58). Coverage.py counts a line "covered" even when the test that touches it fails.

**The routing table this data actually supports**

→ **Self-hosted, Ask/Plan:** explain code, trace bugs, list risks, draft plans — cost-effective at ~78% of frontier quality, ~7× cheaper per prompt
→ **Frontier, even during Ask/Plan:** comparative architecture judgment calls, anything generating code/tests meant to run
→ **Frontier, always:** Execute — files, terminal, tools

**The honest caveat**

This project's own formal quality gate (a stricter, blended 85%/80% bar) still says route both benchmarks to frontier in aggregate — on purpose, to avoid the cherry-picking risk of a task-by-task read. The breakdown above is the practical, cost-optimizing lens; the formal gate is the conservative default. Both are true. Pick based on your risk tolerance.

**Bottom line:** self-hosted earns its place on the specific work it's actually close on — not on everything labeled "Ask/Plan."

---

📄 **Full breakdown with the per-prompt table** → `docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md`

🔗 **Part 1 — the efficiency scorecard** → `docs/MEDIUM_POST_PART1_DEPLOYMENT.md`

🔗 Project benchmarks & docs in repo: `vllm-cursor-coding-worker`

#AIEngineering #LLM #CloudComputing #AWS #DeveloperTools #MLOps #CostOptimization #BuildInPublic

---

## Publishing notes

- Replace file links with the actual Medium URLs after publishing.
- Post a few days after Part 1 so it reads as a sequel.
- Do **not** simplify this to "self-hosted wins for Ask/Plan" — the nuance (which tasks, not all of them) is the actual finding.

---

## Character count

~2,000 characters (LinkedIn allows 3,000; trim hashtags if needed).
