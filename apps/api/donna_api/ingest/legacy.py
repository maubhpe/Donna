"""Existing local parsers (pypdf / python-docx / openpyxl / python-pptx / utf-8).

Moved out of routers.files so Docling and legacy share one upload path.
"""

from __future__ import annotations

import io

from donna_api.ingest.base import ChunkPiece, IngestResult


def window_chunks(text: str, size: int = 1200) -> list[ChunkPiece]:
    chunks: list[ChunkPiece] = []
    body = text or ""
    for i in range(0, max(len(body), 1), size):
        raw = body[i : i + size]
        piece = raw.strip()
        if not piece:
            continue
        lead = len(raw) - len(raw.lstrip())
        start = i + lead
        end = start + len(piece)
        chunks.append(ChunkPiece(locator=f"c.{len(chunks)+1}", text=piece, char_start=start, char_end=end))
    return chunks or [ChunkPiece(locator="c.1", text="", char_start=None, char_end=None)]


def chunk_bytes(filename: str, mime: str, data: bytes) -> IngestResult:
    text = ""
    name = (filename or "").lower()
    mime = mime or ""
    try:
        if name.endswith(".pdf") or mime == "application/pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            pages: list[ChunkPiece] = []
            for i, page in enumerate(reader.pages, start=1):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    pages.append(
                        ChunkPiece(
                            locator=f"p.{i}",
                            text=page_text,
                            char_start=0,
                            char_end=len(page_text),
                        )
                    )
            return IngestResult(chunks=pages or window_chunks(""), engine="legacy", detail="pypdf")
        if name.endswith(".docx"):
            from docx import Document

            doc = Document(io.BytesIO(data))
            text = "\n".join(p.text for p in doc.paragraphs)
            return IngestResult(chunks=window_chunks(text), engine="legacy", detail="python-docx")
        if name.endswith(".xlsx"):
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    parts.append(" ".join("" if c is None else str(c) for c in row))
            text = "\n".join(parts)
            return IngestResult(chunks=window_chunks(text), engine="legacy", detail="openpyxl")
        if name.endswith(".pptx"):
            from pptx import Presentation

            prs = Presentation(io.BytesIO(data))
            parts: list[ChunkPiece] = []
            for i, slide in enumerate(prs.slides, start=1):
                bits = []
                for shape in slide.shapes:
                    if hasattr(shape, "text"):
                        bits.append(shape.text)
                slide_text = "\n".join(bits)
                if slide_text.strip():
                    parts.append(
                        ChunkPiece(
                            locator=f"slide.{i}",
                            text=slide_text,
                            char_start=0,
                            char_end=len(slide_text),
                        )
                    )
            return IngestResult(chunks=parts or window_chunks(""), engine="legacy", detail="python-pptx")
        text = data.decode("utf-8", errors="replace")
        return IngestResult(chunks=window_chunks(text), engine="legacy", detail="utf-8")
    except Exception as exc:
        text = data.decode("utf-8", errors="replace")
        return IngestResult(
            chunks=window_chunks(text),
            engine="legacy",
            detail=f"fallback-decode:{type(exc).__name__}",
        )
