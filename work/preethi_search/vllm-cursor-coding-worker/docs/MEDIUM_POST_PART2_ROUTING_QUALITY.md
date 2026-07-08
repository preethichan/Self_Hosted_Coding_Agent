# Medium Article (Part 2 of 2): Plan on Self-Hosted, Execute on Frontier. Here's Exactly Where the Line Is.

**Subtitle:** I measured self-hosted quality against a frontier model task by task, and the honest answer isn't "yes" or "no": it's "it depends which kind of Ask/Plan work you mean"
**Author:** Preethi Chandrasekaran
**Part 1 (deployment and efficiency scorecard):** `docs/MEDIUM_POST_PART1_DEPLOYMENT.md`
**LinkedIn post:** `docs/LINKEDIN_POST_PART2_ROUTING_QUALITY.md`

---

## Suggested Medium title

**I Compared My Self-Hosted Model to GPT-5.5 Task by Task: Here's Where Self-Hosted Actually Holds Up**

---

## Article body (publish-ready)

### The question Part 1 didn't answer

**Part 1** made the case that self-hosting is a well-built regular road, not a ten-lane toll highway: cheap to run, 4.67× throughput under concurrent load, roughly 7× lower marginal cost per prompt than frontier-equivalent pricing. What it didn't answer: which trips actually need the toll highway, and which ones the regular road gets you to just fine.

That's not a rhetorical question you answer by feel. So I ran the self-hosted model and GPT-5.5 head to head on the same real, code-grounded planning tasks, scored every response with an LLM-judge rubric and (for test generation) objective `pytest` coverage, and instead of collapsing that into one pass/fail verdict, I looked at **which specific kinds of Ask/Plan work actually hold up**, and which don't.

It's impossible for a 7B self-hosted model to out-reason a frontier model across the board; this post doesn't try to argue otherwise. The useful question was never "can it match frontier?" It's "for the volume of everyday Ask/Plan traffic, which requests don't need frontier in the first place?" That breakdown is the point of this post.

---

### The setup: two benchmarks, real pinned code

**Benchmark 1: code-grounded planning (assembly-docs assistant).** Both models get the same 1.4K-token real chunking and ingestion code fixture pinned to every prompt, then answer 6 planning questions that require reading that code, not just general architecture knowledge: mapping functions to pipeline stages, tracing a specific bug, recommending metadata fields, comparing two datastore options, listing risks tied to documented gaps, and drafting a 2-week POC plan.

**Benchmark 2: a 10-turn test-plan session on one pinned function.** Explain, list edge cases, identify risk, recommend mocks, generate tests, find coverage gaps, add tests, and consolidate. The final generated pytest suite is graded with `pytest --cov` against the real function: an objective pass/fail signal, not a vibe.

Full methodology, prompts, and reproduction scripts: `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md` and `docs/TEST_PLAN_USE_CASE_BENCHMARK.md`.

---

### The headline number (and why it hides the useful answer)

Blended across all 6 planning prompts, self-hosted scored **71% of frontier's rubric points** (99/150 vs. 139/150), below the 85% bar this project sets for a blanket "route to self-hosted" call. Taken as one number, that says: route everything to frontier.

But averaging six very different question types into one number erases the more useful signal underneath it. Here's the per-prompt breakdown:

| # | Task type | Self-hosted | Frontier | Self-hosted as percent of frontier |
|---|-----------|--------------|----------|-------------------------------|
| 1 | Map code to pipeline stages, find gaps | 17/25 | 23/25 | 74% |
| 2 | Trace a specific bug through the code | 18/25 | 23/25 | 78% |
| 3 | Recommend metadata fields from the code | 16/25 | 24/25 | 67% |
| 4 | **Compare two datastore architectures** | 10/25 | 24/25 | **42%** |
| 5 | List risks tied to documented gaps | 19/25 | 22/25 | 86% |
| 6 | Draft a 2-week POC plan | 19/25 | 23/25 | 83% |

Five of the six questions (code comprehension, bug tracing, risk review, and plan drafting) land in the **67% to 86%** range. The sixth, a comparative architecture judgment call between two unfamiliar datastore systems, is a clear outlier at **42%**. Drop that one outlier and the other five average **about 78%** of frontier's score, still short of the formal 85% gate, but a meaningfully different picture than "71% across the board."

**What this tells you:** self-hosted's gap isn't uniform. It's narrower on *"read this code and tell me what it does, where it breaks, or what to plan next"* work, and much wider on *"weigh two unfamiliar architectural options and make a judgment call"* work.

---

### Where self-hosted falls apart completely: generating code you'll actually run

The test-plan benchmark tells a sharper version of the same story. On the surface, self-hosted looks close: **89.2% line coverage vs. frontier's 100%** on the final generated pytest suite, that's 89% of frontier's number, arguably "good enough" if you stopped reading there.

Don't stop there. Of self-hosted's 16 generated tests, **only 3 actually pass** (6 fail, 7 error), a **19% pass rate**, against frontier's 58/58 (100%). `pytest --cov` marks a line "covered" the instant it executes, even inside a test that then throws an exception. A suite that's mostly broken can still post a high coverage number. The rubric score on the actual test-writing turns confirms it: self-hosted scored **24% to 48%** of frontier's points on the generate, gap-fill, and consolidate turns; not close.

**The conclusion this benchmark forces:** whatever cost savings you'd get from self-hosted generating tests evaporate the moment someone has to debug why 13 of 16 tests don't run. Don't route test or code generation to self-hosted, even inside an otherwise-self-hosted Ask/Plan workflow: verified, runnable code output needs frontier's reliability.

---

### So where's the actual line? (The routing table this post exists to give you)

Putting both benchmarks together, here's the practical breakdown: not a single blended verdict, but routing by *what kind* of Ask/Plan work it is.

| Route to **self-hosted** (cost-effective, about 78% of frontier quality) | Route to **frontier**, even during Ask/Plan |
|---|---|
| Explain what a piece of pinned code does | Compare unfamiliar architectural options and recommend one |
| Trace a bug or failure back through the code | Generate tests, code snippets, or any artifact meant to run |
| List risks or edge cases tied to documented gaps | High-stakes, one-off architecture sign-off |
| Draft a milestone or POC plan referencing the code | Anything requiring tool calls, files, or a terminal (Execute) |

**Why this is worth the roughly 7× cost difference from Part 1:** the tasks in the left column are exactly the high-volume, repeated, chat-only work that makes up most of a real Ask/Plan session. If self-hosted lands at 78% to 86% of frontier quality on that column at roughly a seventh of the marginal cost, that's a defensible trade for teams optimizing for volume and budget, as long as the tasks in the right column (comparative judgment calls, anything that needs to actually execute) stay on frontier, where the quality gap is largest and the stakes of getting it wrong are highest.

**Where this project's formal quality gate disagrees with that recommendation, on purpose:** `docs/ROUTING_QUALITY.md` sets a strict blended 85 percent and 80 percent bar per benchmark and currently returns `route_to_frontier` for both, because it's designed to protect against exactly the kind of cherry-picking a task-by-task breakdown risks. Treat the table above as the practical, cost-optimizing version of that call (useful if you can tolerate a real, measured quality gap on lower-stakes explanatory work), and the formal gate as the conservative default if you can't. Both numbers are true; they answer different questions.

---

### Honest economics

Hybrid routing is **not** always the lowest line item at moderate volume: the GPU is a fixed hourly cost, not a per-token one.

| Scenario (22 coding days per month, 3 GPU hours per day, 40 Ask and 5 Agent sessions per day) | Est. monthly |
|---|---|
| All Ask and Agent on frontier API (plus Cursor Pro) | about $31 |
| Hybrid: GPU for Ask, frontier for Agent only | about $55 |

**Break-even:** roughly **232 Ask requests per day** before the GPU's fixed cost is offset by avoided frontier API charges. Below that volume, routing *only* the left-hand-column task types above to self-hosted (rather than every Ask/Plan prompt) is what makes the economics work: you're not paying the GPU's fixed cost to run comparative-judgment or code-generation prompts it isn't good at anyway.

Full model: `docs/EFFICIENCY_AND_ROUTING_STORY.md`.

---

### What I learned

**Do this:**
- Break "Ask/Plan quality" down by task type before deciding where to route: a single blended score hides exactly the signal you need
- Treat line and branch coverage as a red flag detector, not a quality score, until you've checked the pass rate
- Reserve frontier for comparative judgment calls and anything generating code meant to run, even inside a nominally "self-hosted" workflow
- Keep Execute (files, terminal, tools) on frontier: that's a hard capability gap, not a quality-tuning decision

**Don't do this:**
- Publish one aggregate quality number and call it the routing decision
- Assume high line coverage means a generated test suite is trustworthy
- Assume a 7B model's comparative reasoning matches a frontier model's just because its code-reading does

---

### Reproduce it yourself

Project: `vllm-cursor-coding-worker`

| Script | Purpose |
|--------|---------|
| `./scripts/run_efficiency_suite.sh` | Batching, prefix cache, KV, cost report (Part 1) |
| `./scripts/run_routing_quality_suite.sh` | Code-grounded Ask/Plan rubric and test-plan coverage (this post) |
| `docs/ASSEMBLY_DOCS_USE_CASE_BENCHMARK.md` | Full per-prompt rubric breakdown |
| `docs/TEST_PLAN_USE_CASE_BENCHMARK.md` | Full 10-turn session and pytest coverage/pass-rate detail |
| `docs/ROUTING_QUALITY.md` | The formal, conservative quality-gated routing table |

---

### Closing thought

"Is self-hosted good enough?" is the wrong question: it assumes one answer covers every prompt you'd send it. The real answer, task by task: yes for reading and explaining code, tracing failures, and drafting plans; no for weighing unfamiliar architectural trade-offs or generating code meant to run. Route accordingly, and the roughly 7× cost advantage from Part 1 is real money saved on exactly the work it's earned on, while frontier keeps the tasks where being wrong is expensive.

That's the actual tradeoff: **plan on self-hosted where it's earned it, execute on frontier always, and don't let one blended benchmark score make either call for you.**

---

**About the author:** Preethi Chandrasekaran, cloud and AI solutions focus (AWS Solutions Architect, Automotive and Manufacturing). Building hands-on projects with measured outcomes, not buzzwords.

---

## STOP: END OF PUBLISHABLE CONTENT. Everything below this line is internal only and must NOT be copied into Medium.

## Medium publishing checklist

- [ ] Link Part 1 at the top and bottom
- [ ] Add the per-prompt rubric table as an image for visual impact
- [ ] Link GitHub repo or portfolio page
- [ ] Tag: Artificial Intelligence, Software Engineering, Cloud Computing, Developer Tools

---

## Claims accuracy reference (internal use only, do not publish verbatim)

**What this table is:** a fact-check appendix for whoever hits "Publish," not a citation list for readers. Each "Source" cell is a **repo-relative file path**: a raw JSON benchmark output file that lives in `vllm-cursor-coding-worker/benchmarks/`. A Medium reader has no access to these files and no reason to see a filename like `assembly_docs_use_case_results.json`; that's why this table sits below the "STOP" marker above and is excluded when you copy the article into Medium.

Before publishing: open each JSON file below and confirm the number in the article body still matches it (benchmarks may have been re-run since this doc was written).

| Claim in article | Source (path relative to repo root) | Valid? |
|---|---|---|
| Per-prompt rubric scores (prompts 1 through 6) | `benchmarks/assembly_docs_use_case_results.json`, `quality_scores` field | Confirmed, measured live |
| 71% blended rubric ratio (99/150 vs 139/150) | `benchmarks/assembly_docs_use_case_results.json` | Confirmed |
| about 78% ratio excluding prompt 4 (89/115) | Computed from the same file | Confirmed; arithmetic check: 89/115 = 77.4% |
| Prompt 4 (datastore comparison) at 42% (10/25 vs 24/25) | `benchmarks/assembly_docs_use_case_results.json` | Confirmed |
| 89.2% line coverage vs 100%, but 19% (3/16) pass rate vs 100% (58/58) | `benchmarks/test_plan_use_case_results.json` | Confirmed, measured live |
| Rubric on generate, gap-fill, and consolidate turns: 24% to 48% of frontier | `benchmarks/test_plan_use_case_results.json`, `quality_scores` field (turns 5, 7, 9) | Confirmed |
| Formal gate verdict: `route_to_frontier` for both benchmarks (85 percent and 80 percent blended bar) | `docs/ROUTING_QUALITY.md` | Confirmed; stated explicitly as the conservative counterpoint to this post's task-level breakdown |
| roughly 7× marginal cost advantage | `benchmarks/assembly_docs_use_case_results.json`, cost fields | Confirmed (from Part 1) |
| 232 per day break-even | `benchmarks/cost_analysis.json` | Confirmed, modeled, not a measured bill |

**If you want reader-facing sourcing in the actual article:** don't paste filenames. The "Reproduce it yourself" section in the Article body above already does this the reader-friendly way, by linking the public scripts a reader could run themselves to regenerate every number.

**Framing note for whoever publishes this:** this post's task-by-task routing recommendation is a *practical, cost-optimizing* reading of the data, distinct from, and explicitly flagged as looser than, this project's own formal quality gate, which still returns `route_to_frontier` in aggregate for both benchmarks. Keep both numbers in the post so a reader can pick the risk tolerance that fits them, rather than presenting the task-level breakdown as if it were the project's official gated verdict.
