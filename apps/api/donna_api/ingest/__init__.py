"""Local matter-document ingest (cw-2).

Prefers Docling when the optional package is installed and usable; otherwise
falls back to the existing pypdf/docx/openpyxl/pptx/text path. Never fetches
URLs — callers pass local bytes only. No cloud OCR, no new egress.
"""

from __future__ import annotations

from donna_api.ingest.base import ChunkPiece, IngestResult
from donna_api.ingest.docling_adapter import docling_available, docling_status
from donna_api.ingest.pipeline import ingest_bytes
from donna_api.ingest.text import text_from_bytes

__all__ = [
    "ChunkPiece",
    "IngestResult",
    "docling_available",
    "docling_status",
    "ingest_bytes",
    "text_from_bytes",
]
