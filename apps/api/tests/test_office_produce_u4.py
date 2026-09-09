"""U4: local Office produce + download-chip metadata."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.message_artifacts import (  # noqa: E402
    artifact_payload,
    attach_artifacts,
    encode_artifacts_trailer,
    split_artifacts,
)
from donna_api.office_produce import (  # noqa: E402
    DOCX_MIME,
    PPTX_MIME,
    XLSX_MIME,
    fill_docx_template,
    normalize_kind,
    office_filename,
    produce_docx,
    produce_office,
    produce_pptx,
    produce_xlsx,
)
from donna_harness.loop import WRITE_TOOLS, closed_tool_schemas  # noqa: E402
from donna_harness.policy import CLOSED_TOOLS, resolve_tool  # noqa: E402


def test_normalize_and_filename() -> None:
    assert normalize_kind("DOCX") == "docx"
    assert normalize_kind("", filename="memo.XLSX") == "xlsx"
    assert office_filename("Settlement Agreement!", "docx") == "Settlement Agreement_.docx"


def test_produce_docx_is_zip() -> None:
    data = produce_docx(title="Memo", body="Liability cap is $1m.\n\nSecond graph.")
    assert data[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        assert "word/document.xml" in names
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "Liability cap" in xml


def test_produce_xlsx_and_pptx() -> None:
    x = produce_xlsx(title="Grid", headers=["A", "B"], rows=[["1", "2"], ["3", "4"]])
    assert x[:2] == b"PK"
    assert XLSX_MIME.endswith("sheet")
    p = produce_pptx(title="Deck", body="Slide one body.\n\nSlide two body.")
    assert p[:2] == b"PK"
    assert PPTX_MIME.endswith("presentation")


def test_produce_office_dispatcher() -> None:
    data, mime, name = produce_office(kind="docx", title="NDA", body="Confidential.", filename="nda")
    assert mime == DOCX_MIME
    assert name == "nda.docx"
    assert data[:2] == b"PK"


def test_fill_docx_template_placeholders() -> None:
    template = produce_docx(title="Form", body="Party: {{party_name}}\nDate: {sign_date}")
    filled = fill_docx_template(template, {"party_name": "Acme Pty Ltd", "sign_date": "9 Sep 2026"})
    with zipfile.ZipFile(io.BytesIO(filled)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    assert "Acme Pty Ltd" in xml
    assert "9 Sep 2026" in xml
    assert "{{party_name}}" not in xml


def test_artifact_trailer_roundtrip() -> None:
    arts = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "filename": "memo.docx",
            "mime": DOCX_MIME,
            "download_url": "/v1/outputs/11111111-1111-1111-1111-111111111111/download",
            "byte_size": 12,
        }
    ]
    content = attach_artifacts("I drafted memo.docx using matter + template from Library.", arts)
    assert "<!--donna-artifacts:" in content
    display, parsed = split_artifacts(content)
    assert "donna-artifacts" not in display
    assert "I drafted memo.docx" in display
    assert len(parsed) == 1
    assert parsed[0]["filename"] == "memo.docx"
    assert artifact_payload(parsed[0])["download_url"].endswith("/download")
    assert encode_artifacts_trailer([]) == ""


def test_produce_office_is_closed_tool() -> None:
    assert "produce_office" in CLOSED_TOOLS
    assert resolve_tool("draft_docx") == "produce_office"
    assert "produce_office" in WRITE_TOOLS
    names = {s["function"]["name"] for s in closed_tool_schemas({"write_deliverable"})}
    assert "produce_office" in names
    assert "draft_docx" in names


def test_rebuild_via_produce_matches_kind() -> None:
    data, mime, name = produce_office(kind="xlsx", title="Table", body="row notes", filename="table")
    assert name.endswith(".xlsx")
    assert mime == XLSX_MIME
    assert len(data) > 40
