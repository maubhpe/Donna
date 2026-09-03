"""Matter vault ingest entrypoint: Docling when local, else legacy parsers."""

from __future__ import annotations

import logging

from donna_api.ingest.base import IngestResult
from donna_api.ingest import docling_adapter, legacy

log = logging.getLogger("donna.ingest")


def ingest_bytes(
    filename: str,
    mime: str,
    data: bytes,
    *,
    prefer_docling: bool = True,
) -> IngestResult:
    """Chunk local file bytes into vault pin pieces. No network.

    Order:
    1. Optional Docling (importable + prefer_docling)
    2. Legacy pypdf/docx/xlsx/pptx/utf-8 path (always available with API deps)
    """
    name = filename or "upload"
    if prefer_docling and docling_adapter.docling_available():
        try:
            result = docling_adapter.convert_bytes(name, data or b"")
            if result.chunks:
                return result
            log.info("docling produced no chunks for %s; falling back to legacy", name)
        except Exception as exc:
            log.warning("docling ingest failed for %s (%s); using legacy", name, type(exc).__name__)
    return legacy.chunk_bytes(name, mime or "", data or b"")
