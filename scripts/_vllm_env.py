"""Shared env helpers for smoke tests and Phase 2 benchmarks."""
from __future__ import annotations

import os
from pathlib import Path


def load_dotenv_simple(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_project_env() -> None:
    load_dotenv_simple(project_root() / ".env")


def api_base() -> str:
    load_project_env()
    base = os.environ.get("VLLM_PUBLIC_URL") or os.environ.get("VLLM_URL", "http://localhost:8000")
    return base.rstrip("/")


def metrics_url() -> str:
    return f"{api_base()}/metrics"


def openai_base() -> str:
    return f"{api_base()}/v1"


def served_model() -> str:
    load_project_env()
    return os.environ.get("SERVED_MODEL_NAME", "qwen-coder-7b")
