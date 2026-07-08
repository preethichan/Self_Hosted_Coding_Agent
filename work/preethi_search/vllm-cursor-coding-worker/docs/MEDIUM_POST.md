# Medium Article — Now Split Into Two Parts

This project's write-up was split into two focused posts instead of one long article:

| Part | Focus | File |
|------|-------|------|
| **Part 1** | Efficiently self-hosting a coding model for everyday coding, QA, and testing work — what was deployed and the measured efficiency/cost numbers (4.67× batching, 1.21× prefix cache, ~7× lower marginal cost, KV cache headroom) | [`docs/MEDIUM_POST_PART1_DEPLOYMENT.md`](MEDIUM_POST_PART1_DEPLOYMENT.md) |
| **Part 2** | Head-to-head comparison vs. a frontier model, broken down task by task — where self-hosted's quality actually holds up (code explanation, bug tracing, risk review, planning) vs. where it doesn't (architecture trade-off judgment, generating runnable tests), and the resulting routing recommendation | [`docs/MEDIUM_POST_PART2_ROUTING_QUALITY.md`](MEDIUM_POST_PART2_ROUTING_QUALITY.md) |

**Why split:** "efficiently served" and "good enough quality" are two separate claims. Part 1
proves the first with measured serving mechanics and cost numbers; Part 2 answers the second
with a task-by-task comparison against frontier, instead of one blended score. Keeping them
separate makes it harder to accidentally imply one proves the other.

See `docs/ROUTING_QUALITY.md` for the underlying quality-gated routing table both posts draw from.
