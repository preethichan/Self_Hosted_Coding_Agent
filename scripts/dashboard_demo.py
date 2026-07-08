#!/usr/bin/env python3
"""Send varied load to vLLM to populate every Grafana dashboard panel."""
import subprocess, json, sys, time, concurrent.futures

API = "http://localhost:6006/v1/chat/completions"
MODEL = "qwen-coder-7b"


def send(system, user, max_tokens):
    body = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
    })
    r = subprocess.run(
        ["curl", "-s", API, "-H", "Content-Type: application/json", "-d", body],
        capture_output=True, text=True,
    )
    try:
        d = json.loads(r.stdout)
        u = d["usage"]
        snippet = d["choices"][0]["message"]["content"][:50].replace("\n", " ")
        pt = u["prompt_tokens"]
        ct = u["completion_tokens"]
        return "prompt={} gen={} | {}...".format(pt, ct, snippet)
    except Exception:
        return "request failed"


def phase1():
    print("=== Phase 1: Quick Burst (10 concurrent) ===")
    print("  Shows: requests/sec spike")
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [
            ex.submit(send, "You are helpful.", "What is {} + {}?".format(i * 7, i * 3), 20)
            for i in range(1, 11)
        ]
        for i, f in enumerate(futs, 1):
            print("  [{}/10] {}".format(i, f.result()))
    print("--- Phase 1 done ---\n")


def phase2():
    print("=== Phase 2: Coding Tasks (increasing complexity) ===")
    print("  Shows: TTFT spread, E2E latency variation, token throughput")
    sys_prompt = "You are an expert Python developer."
    tasks = [
        ("Write a function to check if a number is prime with type hints.", 200),
        ("Implement a thread-safe LRU cache class with get, put, delete.", 400),
        ("Implement Dijkstra shortest path with min-heap, full example, docstrings, type hints.", 500),
        ("Build a complete FastAPI CRUD bookstore app with Pydantic, pagination, error handling.", 600),
    ]
    for i, (prompt, tok) in enumerate(tasks, 1):
        print("  [{}/{}] {}...".format(i, len(tasks), prompt[:50]))
        result = send(sys_prompt, prompt, tok)
        print("    {}".format(result))
    print("--- Phase 2 done ---\n")


def phase3():
    print("=== Phase 3: Prefix Cache Test (same system prompt x8) ===")
    print("  Shows: prefix cache hit rate climbing")
    sys_prompt = (
        "You are Qwen, a senior full-stack software engineer at a top tech company. "
        "You specialize in Python, TypeScript, React, and cloud infrastructure. "
        "You write clean, well-tested, production-quality code with error handling, "
        "type hints, and comments for complex logic."
    )
    utilities = [
        "retry decorator with exponential backoff",
        "async rate limiter with token bucket",
        "CLI arg parser with subcommands",
        "JSON schema validator with custom errors",
        "structured logger with correlation IDs",
        "circuit breaker pattern",
        "connection pool manager",
        "pub-sub event bus",
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [
            ex.submit(send, sys_prompt, "Write a Python module: " + u, 300)
            for u in utilities
        ]
        for i, f in enumerate(futs, 1):
            print("  [repeat {}/8] {}".format(i, f.result()))
    print("--- Phase 3 done ---\n")


def phase4():
    print("=== Phase 4: Heavy Parallel Burst (8 concurrent) ===")
    print("  Shows: running/waiting gauges, KV cache pressure")
    sys_prompt = "You are an expert software architect."
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [
            ex.submit(
                send, sys_prompt,
                "Design microservices architecture #{} for an e-commerce platform "
                "handling 10k req/sec. Include service boundaries, data stores, "
                "message queues, caching, deployment, monitoring, failure modes. "
                "Be thorough.".format(i),
                500,
            )
            for i in range(1, 9)
        ]
        for i, f in enumerate(futs, 1):
            print("  [burst {}/8] {}".format(i, f.result()))
    print("--- Phase 4 done ---\n")


if __name__ == "__main__":
    phase1()
    time.sleep(3)
    phase2()
    time.sleep(3)
    phase3()
    time.sleep(3)
    phase4()
    print("=== ALL DONE === Check Grafana at http://217.18.55.130:3000 (Last 15 min)")
