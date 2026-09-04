"""Phase 2: unstub review tables — extract + verify, no stub path, XLSX."""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.docx_export import build_review_xlsx  # noqa: E402
from donna_api.models import Base, Chunk, File, Matter, Org, ReviewRow, ReviewTable, User  # noqa: E402
from donna_api.review_tables import (  # noqa: E402
    NOT_FOUND,
    export_table_xlsx,
    parse_schema,
    run_review,
    verify_span,
)


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="M", owner_id=user.id)
    session.add_all([org, user, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _add_file(db: Session, *, fid: str, filename: str, text: str, locator: str = "p1") -> File:
    rec = File(
        id=fid,
        org_id="org-1",
        matter_id="matter-1",
        filename=filename,
        mime="application/pdf",
        byte_size=len(text),
        content_hash=fid,
        object_key=f"vault/{fid}",
        created_by="user-1",
    )
    db.add(rec)
    db.flush()
    db.add(
        Chunk(
            id=f"chunk-{fid}",
            file_id=fid,
            matter_id="matter-1",
            ordinal=0,
            locator=locator,
            text=text,
            tsv=text.lower(),
            char_start=0,
            char_end=len(text),
        )
    )
    db.commit()
    return rec


def test_no_stub_write_path() -> None:
    import donna_api.review_tables as mod

    src = inspect.getsource(mod)
    assert "def run_review_stub" not in src
    assert "(stub)" not in src
    assert "run_review" in src


def test_verify_span_substring() -> None:
    source = "This Agreement is governed by the laws of New South Wales."
    quote = "governed by the laws of New South Wales"
    span = verify_span(source, quote)
    assert span is not None
    start, end = span
    assert source[start:end] == quote
    assert verify_span(source, "invented locator text") is None
    assert verify_span(source, "") is None


def test_empty_matter_does_not_fabricate(db: Session) -> None:
    table = ReviewTable(
        id="t-empty",
        matter_id="matter-1",
        name="Empty",
        schema_json=json.dumps(
            [{"key": "law", "label": "Governing law", "type": "text", "prompt": "Governing law"}]
        ),
    )
    db.add(table)
    db.commit()
    rows = run_review(db, table, config={})
    db.commit()
    assert rows == []
    assert db.query(ReviewRow).filter(ReviewRow.table_id == table.id).count() == 0


def test_two_docs_governing_law_and_term(db: Session) -> None:
    _add_file(
        db,
        fid="f1",
        filename="nda-a.pdf",
        text=(
            "Non-Disclosure Agreement. "
            "This Agreement is governed by the laws of New South Wales. "
            "The term of this Agreement is three (3) years from the Effective Date."
        ),
    )
    _add_file(
        db,
        fid="f2",
        filename="nda-b.pdf",
        text=(
            "Mutual NDA. "
            "Governing law: this contract shall be governed by the laws of Victoria. "
            "Term: continues for two years unless terminated earlier."
        ),
    )
    schema = [
        {"key": "governing_law", "label": "Governing law", "type": "text", "prompt": "Governing law"},
        {"key": "term", "label": "Term", "type": "text", "prompt": "Term of the agreement"},
    ]
    table = ReviewTable(
        id="t-run",
        matter_id="matter-1",
        name="NDA pack",
        schema_json=json.dumps(schema),
    )
    db.add(table)
    db.commit()

    cells = run_review(db, table, config={})  # no public model; local extract
    db.commit()

    # 2 files × 2 columns
    assert len(cells) == 4
    by_file: dict[str, dict[str, dict]] = {}
    for c in cells:
        fid = c["file_id"]
        by_file.setdefault(fid, {})[c["field_key"]] = c

    assert set(by_file) == {"f1", "f2"}

    sources = {
        "f1": db.query(Chunk).filter(Chunk.file_id == "f1").one().text,
        "f2": db.query(Chunk).filter(Chunk.file_id == "f2").one().text,
    }

    for fid, cols in by_file.items():
        for key, cell in cols.items():
            val = (cell.get("field_value") or "").strip()
            assert "(stub)" not in val
            assert val  # real extract or explicit not found
            pin = cell.get("pin")
            if val.lower() == NOT_FOUND:
                assert pin is None
            else:
                assert pin is not None, f"{fid}/{key} non-empty without pin"
                quote = pin.get("quote") or pin.get("snippet") or ""
                assert quote, f"{fid}/{key} pin missing quote"
                assert quote in sources[fid], f"{fid}/{key} quote not in source"
                assert pin.get("file_id") == fid

    # At least governing law should hit on both docs with local token extract.
    assert by_file["f1"]["governing_law"]["field_value"].lower() != NOT_FOUND
    assert by_file["f2"]["governing_law"]["field_value"].lower() != NOT_FOUND


def test_xlsx_export_columns(db: Session) -> None:
    _add_file(
        db,
        fid="f1",
        filename="nda-a.pdf",
        text="Governing law is New South Wales. Term is three years.",
    )
    schema = parse_schema(
        [
            {"key": "governing_law", "label": "Governing law", "prompt": "Governing law"},
            {"key": "term", "label": "Term", "prompt": "Term"},
        ]
    )
    table = ReviewTable(
        id="t-xlsx",
        matter_id="matter-1",
        name="Grid",
        schema_json=json.dumps(schema),
    )
    db.add(table)
    db.commit()
    run_review(db, table, config={})
    db.commit()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    data = export_table_xlsx(table, rows)
    assert data[:2] == b"PK"  # zip/xlsx magic
    from openpyxl import load_workbook
    import io

    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    assert "Governing law" in header
    assert "Term" in header
    assert ws.max_row >= 2  # header + at least one data row


def test_build_review_xlsx_empty_ok() -> None:
    schema = [{"key": "a", "label": "A"}]
    raw = build_review_xlsx(schema, [])
    assert raw[:2] == b"PK"
