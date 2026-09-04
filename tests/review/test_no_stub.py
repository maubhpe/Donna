"""Phase 2: review tables never write (stub); pins quote-substring verified."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT / "packages" / "harness"))

from donna_api.models import Base, Chunk, File, Matter, Org, ReviewTable, User  # noqa: E402
from donna_api.review_tables import (  # noqa: E402
    NOT_FOUND,
    export_table_xlsx,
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


def _add_file(db: Session, *, file_id: str, filename: str, text: str) -> File:
    rec = File(
        id=file_id,
        org_id="org-1",
        matter_id="matter-1",
        filename=filename,
        mime="text/plain",
        byte_size=len(text),
        content_hash=file_id,
        object_key=f"vault/{file_id}",
        created_by="user-1",
    )
    chunk = Chunk(
        id=f"chunk-{file_id}",
        file_id=file_id,
        matter_id="matter-1",
        ordinal=0,
        locator="p1",
        text=text,
        tsv=text.lower(),
        char_start=0,
        char_end=len(text),
    )
    db.add_all([rec, chunk])
    db.flush()
    return rec


def test_source_has_no_stub_write_path() -> None:
    src = (ROOT / "apps" / "api" / "donna_api" / "review_tables.py").read_text(encoding="utf-8")
    assert "(stub)" not in src
    assert "run_review_stub" not in src


def test_empty_matter_does_not_fabricate_docs(db: Session) -> None:
    table = ReviewTable(
        id="t-empty",
        matter_id="matter-1",
        name="Empty",
        schema_json=json.dumps(
            [{"key": "governing_law", "label": "Governing law", "prompt": "Governing law"}]
        ),
    )
    db.add(table)
    db.commit()
    rows = run_review(db, table, config={})
    db.commit()
    assert rows == []
    assert "(stub)" not in json.dumps(rows).lower()


def test_two_files_governing_law_and_term(db: Session) -> None:
    _add_file(
        db,
        file_id="f1",
        filename="nda-a.pdf",
        text=(
            "This Non-Disclosure Agreement is governed by the laws of New South Wales. "
            "The Term of this Agreement is three (3) years from the Effective Date."
        ),
    )
    _add_file(
        db,
        file_id="f2",
        filename="nda-b.pdf",
        text=(
            "Governing law: This agreement shall be governed by the laws of Victoria. "
            "Term: The confidentiality obligations continue for five years."
        ),
    )
    schema = [
        {"key": "governing_law", "label": "Governing law", "prompt": "Governing law"},
        {"key": "term", "label": "Term", "prompt": "Term duration years"},
    ]
    table = ReviewTable(
        id="t-run",
        matter_id="matter-1",
        name="NDA grid",
        schema_json=json.dumps(schema),
    )
    db.add(table)
    db.commit()

    cells = run_review(db, table, config={})
    db.commit()

    blob = json.dumps(cells)
    assert "(stub)" not in blob.lower()
    assert "run_review_stub" not in blob

    # Two files × two columns = four cells
    assert len(cells) == 4
    by_file: dict[str, dict[str, dict]] = {}
    for c in cells:
        fid = c["file_id"]
        by_file.setdefault(fid, {})[c["field_key"]] = c

    assert set(by_file) == {"f1", "f2"}
    for fid, fields in by_file.items():
        assert set(fields) == {"governing_law", "term"}
        for key, cell in fields.items():
            value = (cell.get("field_value") or "").strip()
            assert value
            assert "stub" not in value.lower()
            pin = cell.get("pin")
            if value.lower() == NOT_FOUND:
                assert pin is None
            else:
                assert isinstance(pin, dict)
                quote = str(pin.get("quote") or pin.get("snippet") or "")
                assert quote, f"non-empty cell {fid}/{key} missing quote pin"
                # Quote must be a substring of the source file text
                src = db.get(Chunk, f"chunk-{fid}").text
                assert quote in src
                span = verify_span(src, quote)
                assert span is not None


def test_xlsx_export_has_schema_columns(db: Session) -> None:
    _add_file(
        db,
        file_id="fx",
        filename="msa.txt",
        text="Governing law is New South Wales. Term is two years.",
    )
    schema = [
        {"key": "governing_law", "label": "Governing law", "prompt": "Governing law"},
        {"key": "term", "label": "Term", "prompt": "Term"},
    ]
    table = ReviewTable(
        id="t-xlsx",
        matter_id="matter-1",
        name="Export",
        schema_json=json.dumps(schema),
    )
    db.add(table)
    db.commit()
    cells = run_review(db, table, config={})
    db.commit()
    from donna_api.models import ReviewRow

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
    assert len(list(ws.iter_rows(min_row=2))) >= 1
