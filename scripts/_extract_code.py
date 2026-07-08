"""Pull fenced code blocks out of LLM chat responses."""
from __future__ import annotations

import re

FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_python_blocks(text: str) -> list[str]:
    """Return all fenced ```python ...``` (or bare ```) code blocks in order."""
    return [block.strip("\n") for block in FENCE_RE.findall(text)]


def extract_largest_python_block(text: str) -> str | None:
    """Return the longest fenced code block, or None if none found.

    Used to pick "the test file" out of a response that may also include
    prose explaining the tests.
    """
    blocks = extract_python_blocks(text)
    if not blocks:
        return None
    return max(blocks, key=len)


def looks_like_pytest(code: str) -> bool:
    """Heuristic check that a code block is actually a pytest test module."""
    return bool(re.search(r"\bdef test_\w+\s*\(", code)) or "import pytest" in code
