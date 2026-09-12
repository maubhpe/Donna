"""Join ingest_bytes chunks into scrubbed plain text (Matter + Library)."""

from __future__ import annotations

from donna_api.ingest.pipeline import ingest_bytes
from donna_api.promote import scrub_text

_DEFAULT_MAX = 20000


def text_from_bytes(
    filename: str,
    mime: str,
    data: bytes,
    *,
    max_len: int = _DEFAULT_MAX,
    prefer_docling: bool = True,
) -> str:
    """Extract readable text from local Office/PDF/text bytes. No network."""
    if not data:
        return ""
    result = ingest_bytes(
        filename or "upload",
        mime or "",
        data,
        prefer_docling=prefer_docling,
    )
    joined = "\n\n".join(
        (piece.text or "").strip() for piece in result.chunks if (piece.text or "").strip()
    )
    if not joined.strip():
        return ""
    return scrub_text(joined, max_len=max_len)
