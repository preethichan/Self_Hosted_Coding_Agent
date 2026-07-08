"""
POC ingestion/chunking module for the assembly-instruction document assistant.

Scope: turn flat-pack furniture assembly PDFs (IKEA-style manuals) into
retrievable chunks with metadata. POC-quality code to get a demo working
fast, not a production pipeline. Has known gaps documented in each
function's docstring below.

Pipeline stage covered here: ingest -> chunk -> (partial) metadata.
Embedding, retrieval, and generation are NOT implemented (see
`build_index` / `search` for placeholders).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


STEP_PATTERN = re.compile(r"^Step\s+(\d+):\s*(.*)$", re.IGNORECASE)
WARNING_PATTERN = re.compile(r"^Warning:\s*(.*)$", re.IGNORECASE)
PART_LIST_PATTERN = re.compile(r"^Part list:\s*(.*)$", re.IGNORECASE)
DIAGRAM_NOTE_PATTERN = re.compile(r"^Diagram note:\s*(.*)$", re.IGNORECASE)


@dataclass
class Page:
    number: int
    text: str
    has_images: bool = False


@dataclass
class Chunk:
    chunk_id: str
    text: str
    page_number: int
    metadata: dict = field(default_factory=dict)


def extract_pages(pdf_bytes_by_page: list[tuple[str, bool]]) -> list[Page]:
    """Extract text pages from a pre-parsed PDF.

    Accepts already-parsed (raw_text, has_images) tuples so chunking can be
    tested without a PDF dependency (real pipeline would use pdfplumber /
    PyMuPDF against an S3 object).

    KNOWN GAP: pages where `has_images=True` (diagram-heavy pages with only
    a short caption) still return `text` as-is. We do NOT OCR the diagram
    artwork itself, so instructions inside the image (arrows, callouts,
    torque values next to a bolt icon) are silently dropped. Only caption
    text that happens to exist as regular PDF text survives.
    """
    pages: list[Page] = []
    for i, (text, has_images) in enumerate(pdf_bytes_by_page, start=1):
        pages.append(Page(number=i, text=text.strip(), has_images=has_images))
    return pages


def chunk_by_step(pages: list[Page], max_chars: int = 800) -> list[Chunk]:
    """Group page text into chunks anchored on "Step N:" markers.

    A new chunk starts whenever a line matches STEP_PATTERN. Any other
    line (including Warning / Part list / Diagram note lines) is appended
    to whichever step chunk is currently open.

    KNOWN GAP #1: a Warning printed on the page *before* the step it
    applies to (common flat-pack layout, e.g. "two people required"
    printed above Step 7 but describing the lift in Step 8) attaches to
    the wrong step's chunk. No lookahead associates it with the step below.

    KNOWN GAP #2: `max_chars` is checked but never enforced -- see the
    overflow branch below, which appends the line anyway instead of
    splitting. A step with no following step marker can grow unbounded.
    """
    chunks: list[Chunk] = []
    current_step_num: int | None = None
    current_lines: list[str] = []
    current_page = 1

    def flush() -> None:
        if current_step_num is None and not current_lines:
            return
        text = "\n".join(current_lines).strip()
        if not text:
            return
        chunk_id = f"step-{current_step_num}" if current_step_num is not None else f"preamble-p{current_page}"
        chunks.append(Chunk(chunk_id=chunk_id, text=text, page_number=current_page))

    for page in pages:
        for line in page.text.splitlines():
            line = line.strip()
            if not line:
                continue
            step_match = STEP_PATTERN.match(line)
            if step_match:
                flush()
                current_step_num = int(step_match.group(1))
                current_lines = [line]
                current_page = page.number
                continue
            if sum(len(l) for l in current_lines) + len(line) > max_chars:
                current_lines.append(line)  # gap: no actual split happens
                continue
            current_lines.append(line)

    flush()
    return chunks


def enrich_metadata(chunk: Chunk) -> Chunk:
    """Attach searchable metadata to a chunk in-place.

    Populated today: `step_number` (parsed from chunk_id), `is_warning`
    (crude substring check).

    KNOWN GAP: fields a step/warning search actually needs are missing:
      - `warning_level` ("safety" vs "informational") -- never derived,
        even though WARNING_PATTERN above is unused here.
      - `diagram_ref` (which figure a step refers to) -- never extracted,
        so "show the diagram for step 3" can't be answered from metadata.
      - `part_ids` (parts consumed by a step) -- PART_LIST_PATTERN is
        defined but never applied to chunk text.
    """
    metadata: dict = {}
    if chunk.chunk_id.startswith("step-"):
        metadata["step_number"] = int(chunk.chunk_id.split("-", 1)[1])
    metadata["is_warning"] = "warning" in chunk.text.lower()
    chunk.metadata = metadata
    return chunk


def build_index(chunks: list[Chunk]) -> list[Chunk]:
    """Placeholder 'index' for retrieval.

    KNOWN GAP: a Python list, not a real index -- no embedding step, no
    OpenSearch/pgvector client, no similarity search. Exists only as a
    single call site to later swap in embed -> upsert -> return handle.
    """
    return list(chunks)


def search(index: list[Chunk], query: str, top_k: int = 3) -> list[Chunk]:
    """Naive substring search over the placeholder index.

    KNOWN GAP: case-insensitive substring match only. No embeddings, no
    relevance ranking beyond "query appears in text", and no use of the
    `metadata` dict from `enrich_metadata` (e.g. can't filter to
    `is_warning=True` chunks even though that field exists).
    """
    query_lower = query.lower()
    matches = [c for c in index if query_lower in c.text.lower()]
    return matches[:top_k]
