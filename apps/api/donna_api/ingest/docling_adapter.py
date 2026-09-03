"""Optional local Docling adapter.

Uses DocumentStream(bytes) only — never a URL — so ingest cannot open egress.
When `docling` is not installed (or convert fails), callers fall back to legacy.
Heavy ML deps are intentionally not a hard requirement of donna_api.
"""

from __future__ import annotations

import io
import logging
from typing import Any

from donna_api.ingest.base import ChunkPiece, IngestResult
from donna_api.ingest.legacy import window_chunks

log = logging.getLogger("donna.ingest.docling")

# Window size when Docling returns one markdown blob without page breaks.
_WINDOW = 1200


def docling_available() -> bool:
    try:
        import docling  # noqa: F401
        from docling.document_converter import DocumentConverter  # noqa: F401

        return True
    except Exception:
        return False


def docling_status() -> dict[str, Any]:
    ok = docling_available()
    return {
        "available": ok,
        "engine": "docling" if ok else "legacy",
        "detail": (
            "Docling importable; ingest prefers DocumentStream(local bytes)."
            if ok
            else "docling not installed; vault upload uses legacy local parsers."
        ),
        "install": "pip install 'docling>=2.0,<3'  # optional; large local ML deps",
    }


def _pieces_from_document(doc: Any, markdown: str) -> list[ChunkPiece]:
    """Prefer page-aware export; else window the markdown/plaintext."""
    pages: list[ChunkPiece] = []
    # DoclingDocument may expose iterate_items / pages depending on version.
    try:
        page_nos = set()
        for item, _level in doc.iterate_items():  # type: ignore[attr-defined]
            prov = getattr(item, "prov", None) or []
            for p in prov:
                page_nos.add(int(getattr(p, "page_no", 0) or 0))
        if page_nos:
            # Rebuild per-page text from markdown headings if available is hard;
            # fall through to windowed markdown but keep page count in locators
            # only when we can split cleanly. Prefer markdown windows.
            pass
    except Exception:
        pass
    text = (markdown or "").strip()
    if not text:
        try:
            text = (doc.export_to_text() or "").strip()  # type: ignore[attr-defined]
        except Exception:
            text = ""
    if not text:
        return window_chunks("")
    # Split on form-feed or explicit page markers if Docling emitted them.
    if "\f" in text:
        for i, part in enumerate(text.split("\f"), start=1):
            part = part.strip()
            if part:
                pages.append(
                    ChunkPiece(locator=f"p.{i}", text=part, char_start=0, char_end=len(part))
                )
        return pages or window_chunks(text)
    return window_chunks(text, size=_WINDOW)


def convert_bytes(filename: str, data: bytes) -> IngestResult:
    """Convert local bytes via Docling. Raises if Docling missing or convert fails."""
    if not data:
        return IngestResult(chunks=window_chunks(""), engine="docling", detail="empty")
    from docling.datamodel.base_models import DocumentStream
    from docling.document_converter import DocumentConverter

    stream = DocumentStream(name=filename or "upload.bin", stream=io.BytesIO(data))
    converter = DocumentConverter()
    # Local stream only — do not pass http(s) sources.
    result = converter.convert(stream)
    doc = getattr(result, "document", None)
    if doc is None:
        raise RuntimeError("docling returned no document")
    try:
        md = doc.export_to_markdown() or ""
    except Exception:
        md = ""
    chunks = _pieces_from_document(doc, md)
    return IngestResult(
        chunks=chunks,
        engine="docling",
        detail=f"pages={len(chunks)}",
    )
