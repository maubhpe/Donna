"""cw-2: local Docling/legacy ingest + citation pin shape (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.citations import pin_from_hit, pin_dict  # noqa: E402
from donna_api.ingest import docling_available, docling_status, ingest_bytes  # noqa: E402
from donna_api.ingest.legacy import window_chunks  # noqa: E402


def test_docling_status_reports_local_only_contract():
    st = docling_status()
    assert "available" in st
    assert st["engine"] in {"docling", "legacy"}
    assert "install" in st
    # Import probe must not require network; availability mirrors importability.
    assert st["available"] is docling_available()


def test_legacy_plain_text_windows_and_locators():
    body = ("alpha beta gamma " * 80).strip()
    result = ingest_bytes("note.txt", "text/plain", body.encode("utf-8"), prefer_docling=False)
    assert result.engine == "legacy"
    assert result.chunks
    assert result.chunks[0].locator.startswith("c.")
    assert all(c.text for c in result.chunks)
    # char spans are contiguous-ish within the source windowing
    assert result.chunks[0].char_start is not None


def test_window_chunks_empty_safe():
    pieces = window_chunks("")
    assert len(pieces) == 1
    assert pieces[0].locator == "c.1"


def test_ingest_prefers_legacy_when_docling_forced_off():
    data = b"# Heading\n\nConfidentiality survives termination.\n"
    result = ingest_bytes("nda.md", "text/markdown", data, prefer_docling=False)
    assert result.engine == "legacy"
    joined = " ".join(c.text for c in result.chunks)
    assert "Confidentiality" in joined


def test_citation_pin_shape_for_la():
    hit = {
        "file_id": "f1",
        "chunk_id": "c1",
        "filename": "nda.pdf",
        "locator": "p.2",
        "ordinal": 1,
        "snippet": "The Receiving Party shall…",
        "score": 0.9,
        "source": "fts",
        "start": 10,
        "end": 40,
    }
    pin = pin_from_hit(hit)
    assert pin["file_id"] == "f1"
    assert pin["chunk_id"] == "c1"
    assert pin["locator"] == "p.2"
    assert pin["filename"] == "nda.pdf"
    assert pin["start"] == 10
    assert pin["end"] == 40
    assert pin["snippet"].startswith("The Receiving")
    assert pin["quote"] == pin["snippet"]
    bare = pin_dict(file_id="f2", locator="c.3", snippet="x" * 500)
    assert len(bare["snippet"]) == 400
