"""Phase 2 review tables: deterministic extract, no stub, no Ollama."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "shared-py"))
sys.path.insert(0, str(REPO / "packages" / "harness"))

from donna_api.extract import NOT_FOUND, extract_field, verify_span  # noqa: E402
from donna_api.models import Base, Chunk, File, Matter, Org, ReviewTable, User  # noqa: E402
from donna_api.review_tables import parse_schema  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "liability_cap.txt").read_text(encoding="utf-8")
PLANTED = "The liability cap is $1,000,000 per claim."


def test_extract_field_recovers_planted_sentence() -> None:
    hit = extract_field(FIXTURE, "What is the liability cap?")
    assert hit["verified"] is True
    assert PLANTED in hit["quote"]
    assert "$1,000,000" in hit["answer"]
    assert verify_span(FIXTURE, hit["quote"]) is True


def test_extract_field_unknown_question_is_not_found() -> None:
    hit = extract_field(FIXTURE, "What is the governing arbitration venue in Mars?")
    assert hit["answer"] == NOT_FOUND
    assert hit["verified"] is False
    assert hit["quote"] == ""


def test_verify_span_fail_closed() -> None:
    assert verify_span(FIXTURE, PLANTED) is True
    assert verify_span(FIXTURE, "The liability cap is $9,999,999 per claim.") is False
    assert verify_span(FIXTURE, "") is False
    assert verify_span("", PLANTED) is False
    squeezed = "The   liability   cap is $1,000,000 per claim."
    assert verify_span(FIXTURE, squeezed) is True


def test_parse_schema_accepts_prompt_columns() -> None:
    cols = parse_schema(
        [
            {
                "key": "liability_cap",
                "label": "Liability cap",
                "prompt": "What is the liability cap?",
            }
        ]
    )
    assert cols[0]["key"] == "liability_cap"
    assert "liability cap" in cols[0]["prompt"].lower() or "liability cap" in cols[0]["label"].lower()


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="NDA", owner_id=user.id)
    rec = File(
        id="file-1",
        org_id=org.id,
        matter_id=matter.id,
        filename="nda.txt",
        mime="text/plain",
        byte_size=len(FIXTURE.encode("utf-8")),
        content_hash="hash-1",
        object_key="obj-1",
        created_by=user.id,
    )
    chunk = Chunk(
        id="chunk-1",
        matter_id=matter.id,
        file_id=rec.id,
        ordinal=0,
        locator="c.1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    table = ReviewTable(
        id="table-1",
        matter_id=matter.id,
        name="NDA review",
        schema_json=json.dumps(
            [
                {
                    "key": "liability_cap",
                    "label": "Liability cap",
                    "type": "text",
                    "prompt": "What is the liability cap?",
                }
            ]
        ),
    )
    session.add_all([org, user, matter, rec, chunk, table])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_run_review_table_plants_and_recovers(db: Session) -> None:
    from donna_api.review_tables import run_review_table

    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(db, table, config={"inference": {"base_url": ""}})
    blob = json.dumps(rows, default=str)
    assert "(stub)" not in blob
    assert "$1,000,000" in blob or PLANTED in blob
    values = []
    for item in rows:
        if isinstance(item, dict):
            values.append(str(item.get("field_value") or item.get("value") or ""))
            for cell in item.get("cells") or []:
                values.append(str(cell.get("value") or ""))
    joined = " ".join(values)
    assert "(stub)" not in joined
    assert "$1,000,000" in joined or PLANTED in joined
    assert NOT_FOUND not in joined.lower() or "$1,000,000" in joined


def test_active_review_router_uses_extract_runner() -> None:
    src = (Path(__file__).resolve().parents[1] / "donna_api" / "routers" / "review.py").read_text(
        encoding="utf-8"
    )
    assert "run_review_stub" not in src
    assert "run_review_table" in src
    assert "file_ids" in src
    assert "primary_file_id" in src
    assert "correlate_file_ids" in src
    assert "correlate_mode" in src
    assert "row_file_ids" in src
    assert "run_tabular_fill" in src
    assert "export-output" in src
    assert "@router.patch" in src


def test_run_review_table_respects_file_ids(db: Session) -> None:
    from donna_api.models import Chunk, File, ReviewRow
    from donna_api.review_tables import run_review_table

    other = File(
        id="file-2",
        org_id="org-1",
        matter_id="matter-1",
        filename="other.txt",
        mime="text/plain",
        byte_size=3,
        content_hash="hash-2",
        object_key="obj-2",
        created_by="user-1",
    )
    chunk = Chunk(
        id="chunk-2",
        matter_id="matter-1",
        file_id=other.id,
        ordinal=0,
        locator="c.1",
        text="No liability language here.",
        char_start=0,
        char_end=28,
    )
    db.add_all([other, chunk])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(db, table, config={"inference": {"base_url": ""}}, file_ids=["file-1"])
    file_ids = {r.get("file_id") for r in rows if isinstance(r, dict)}
    assert file_ids == {"file-1"}
    assert {r.get("row_index") for r in rows} == {0}
    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    assert {r.file_id for r in stored} == {"file-1"}
    assert {r.row_index for r in stored} == {0}


def test_run_review_table_primary_one_row_not_per_file(db: Session) -> None:
    """F2: primary + correlate yields ONE row, not one row per file."""
    from donna_api.models import Chunk, File, ReviewRow
    from donna_api.review_tables import run_review_table

    other = File(
        id="file-2",
        org_id="org-1",
        matter_id="matter-1",
        filename="schedule.txt",
        mime="text/plain",
        byte_size=40,
        content_hash="hash-2",
        object_key="obj-2",
        created_by="user-1",
    )
    chunk = Chunk(
        id="chunk-2",
        matter_id="matter-1",
        file_id=other.id,
        ordinal=0,
        locator="c.1",
        text="Schedule only — no liability cap here.",
        char_start=0,
        char_end=38,
    )
    db.add_all([other, chunk])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        primary_file_id="file-1",
        correlate_file_ids=["file-2"],
    )
    assert len(rows) == 1  # one column × one primary row
    assert rows[0]["file_id"] == "file-1"
    assert rows[0]["row_index"] == 0
    assert rows[0]["source_kind"] == "primary"
    assert "$1,000,000" in (rows[0]["field_value"] or "") or PLANTED in (rows[0]["field_value"] or "")
    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    assert len(stored) == 1
    assert stored[0].file_id == "file-1"


def test_run_review_table_correlate_enriches_missing_primary(db: Session) -> None:
    """When primary lacks the answer, a correlate file can enrich the cell (cited)."""
    from donna_api.models import Chunk, File
    from donna_api.review_tables import run_review_table

    primary = File(
        id="file-p",
        org_id="org-1",
        matter_id="matter-1",
        filename="main.txt",
        mime="text/plain",
        byte_size=20,
        content_hash="hash-p",
        object_key="obj-p",
        created_by="user-1",
    )
    primary_chunk = Chunk(
        id="chunk-p",
        matter_id="matter-1",
        file_id=primary.id,
        ordinal=0,
        locator="c.1",
        text="Parties agree to negotiate in good faith on operational matters only.",
        char_start=0,
        char_end=68,
    )
    schedule = File(
        id="file-s",
        org_id="org-1",
        matter_id="matter-1",
        filename="schedule-a.txt",
        mime="text/plain",
        byte_size=len(FIXTURE.encode("utf-8")),
        content_hash="hash-s",
        object_key="obj-s",
        created_by="user-1",
    )
    schedule_chunk = Chunk(
        id="chunk-s",
        matter_id="matter-1",
        file_id=schedule.id,
        ordinal=0,
        locator="c.1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    db.add_all([primary, primary_chunk, schedule, schedule_chunk])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        primary_file_id="file-p",
        correlate_file_ids=["file-s"],
    )
    assert len(rows) == 1
    assert rows[0]["file_id"] == "file-p"
    assert rows[0]["source_kind"] == "correlate"
    assert rows[0]["cite_file_id"] == "file-s"
    assert "$1,000,000" in (rows[0]["field_value"] or "") or PLANTED in (rows[0]["field_value"] or "")
    assert "via" in (rows[0]["locator"] or "").lower() or "schedule" in (rows[0]["locator"] or "").lower()
    pin = rows[0].get("pin") or {}
    assert pin.get("file_id") == "file-s"


def test_run_review_table_intersect_requires_overlap(db: Session) -> None:
    """Intersect keeps primary answer only when a correlate file also hits."""
    from donna_api.models import Chunk, File
    from donna_api.review_tables import run_review_table

    primary = File(
        id="file-ip",
        org_id="org-1",
        matter_id="matter-1",
        filename="primary.txt",
        mime="text/plain",
        byte_size=len(FIXTURE.encode("utf-8")),
        content_hash="hash-ip",
        object_key="obj-ip",
        created_by="user-1",
    )
    primary_chunk = Chunk(
        id="chunk-ip",
        matter_id="matter-1",
        file_id=primary.id,
        ordinal=0,
        locator="c.1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    silent = File(
        id="file-is",
        org_id="org-1",
        matter_id="matter-1",
        filename="silent.txt",
        mime="text/plain",
        byte_size=20,
        content_hash="hash-is",
        object_key="obj-is",
        created_by="user-1",
    )
    silent_chunk = Chunk(
        id="chunk-is",
        matter_id="matter-1",
        file_id=silent.id,
        ordinal=0,
        locator="c.1",
        text="Party names and signature blocks only.",
        char_start=0,
        char_end=38,
    )
    both = File(
        id="file-ib",
        org_id="org-1",
        matter_id="matter-1",
        filename="also-cap.txt",
        mime="text/plain",
        byte_size=len(FIXTURE.encode("utf-8")),
        content_hash="hash-ib",
        object_key="obj-ib",
        created_by="user-1",
    )
    both_chunk = Chunk(
        id="chunk-ib",
        matter_id="matter-1",
        file_id=both.id,
        ordinal=0,
        locator="c.1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    db.add_all([primary, primary_chunk, silent, silent_chunk, both, both_chunk])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None

    miss = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        primary_file_id="file-ip",
        correlate_file_ids=["file-is"],
        correlate_mode="intersect",
    )
    assert len(miss) == 1
    assert miss[0]["field_value"] == NOT_FOUND

    hit = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        primary_file_id="file-ip",
        correlate_file_ids=["file-ib"],
        correlate_mode="intersect",
    )
    assert len(hit) == 1
    assert hit[0]["file_id"] == "file-ip"
    assert hit[0]["source_kind"] == "intersect"
    assert "$1,000,000" in (hit[0]["field_value"] or "") or PLANTED in (hit[0]["field_value"] or "")


def test_review_tables_ui_lists_enabled_tools_and_skills_dynamically() -> None:
    """F2 DoD: column dropdown is dynamic Tools+Skills, not a hardcoded four."""
    ui = (
        Path(__file__).resolve().parents[2]
        / "web-next"
        / "lib"
        / "review-tables.tsx"
    ).read_text(encoding="utf-8")
    assert "buildActionOptions" in ui
    assert "Tool ·" in ui and "Skill ·" in ui
    assert "primary_file_id" in ui
    assert "correlate_file_ids" in ui
    assert "lib:" in ui or "Library ·" in ui
    assert "correlate_mode" in ui
    assert '["cite_sources"' not in ui
    assert "Cite sources / Read matter" not in ui


def test_parse_schema_keeps_skill_id() -> None:
    cols = parse_schema(
        [{"key": "cap", "label": "Cap", "prompt": "", "skill_id": "skill-1"}]
    )
    assert cols[0]["skill_id"] == "skill-1"


def test_export_xlsx_has_planted_value(db: Session) -> None:
    from donna_api.models import ReviewRow
    from donna_api.review_tables import export_table_xlsx, run_review_table

    table = db.get(ReviewTable, "table-1")
    assert table is not None
    run_review_table(db, table, config={"inference": {"base_url": ""}})
    db.flush()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    data = export_table_xlsx(table, rows)
    assert data[:2] == b"PK"  # zip/xlsx
    assert b"(stub)" not in data


def test_run_review_table_library_correlate_enriches(db: Session) -> None:
    """LA-enabled Library shelf item can enrich when primary is silent (lib: id)."""
    from donna_api.models import Chunk, File, LibraryCollection, LibraryItem
    from donna_api.review_tables import run_review_table

    primary = File(
        id="file-lp",
        org_id="org-1",
        matter_id="matter-1",
        filename="silent.txt",
        mime="text/plain",
        byte_size=20,
        content_hash="hash-lp",
        object_key="obj-lp",
        created_by="user-1",
    )
    primary_chunk = Chunk(
        id="chunk-lp",
        matter_id="matter-1",
        file_id=primary.id,
        ordinal=0,
        locator="c.1",
        text="Parties agree to negotiate in good faith on operational matters only.",
        char_start=0,
        char_end=68,
    )
    coll = LibraryCollection(id="coll-1", org_id="org-1", key="forms", name="Forms")
    item = LibraryItem(
        id="lib-item-1",
        org_id="org-1",
        collection_id=coll.id,
        title="Cap schedule",
        filename="cap.txt",
        body_text=FIXTURE,
        summary=FIXTURE[:80],
    )
    db.add_all([primary, primary_chunk, coll, item])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        primary_file_id="file-lp",
        correlate_file_ids=["lib:lib-item-1"],
    )
    assert len(rows) == 1
    assert rows[0]["file_id"] == "file-lp"
    assert rows[0]["source_kind"] == "correlate"
    assert rows[0]["cite_file_id"] == "lib-item-1"
    assert "$1,000,000" in (rows[0]["field_value"] or "") or PLANTED in (rows[0]["field_value"] or "")
    pin = rows[0].get("pin") or {}
    assert pin.get("library_item_id") == "lib-item-1"



def test_run_tabular_fill_one_row_per_document(db: Session) -> None:
    """CH3b: row_file_ids → one grid row per matter document (not F2 single-primary)."""
    from donna_api.models import Chunk, File, ReviewRow
    from donna_api.review_tables import run_tabular_fill

    f1 = File(
        id="file-t1",
        org_id="org-1",
        matter_id="matter-1",
        filename="a.txt",
        mime="text/plain",
        byte_size=10,
        content_hash="hash-t1",
        object_key="obj-t1",
        created_by="user-1",
    )
    f2 = File(
        id="file-t2",
        org_id="org-1",
        matter_id="matter-1",
        filename="b.txt",
        mime="text/plain",
        byte_size=10,
        content_hash="hash-t2",
        object_key="obj-t2",
        created_by="user-1",
    )
    c1 = Chunk(
        id="ch-t1",
        matter_id="matter-1",
        file_id=f1.id,
        ordinal=0,
        locator="p1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    other_text = "Governing law is Victoria South Wales. " + FIXTURE
    c2 = Chunk(
        id="ch-t2",
        matter_id="matter-1",
        file_id=f2.id,
        ordinal=0,
        locator="p1",
        text=other_text,
        char_start=0,
        char_end=len(other_text),
    )
    table = ReviewTable(
        id="rt-tab",
        matter_id="matter-1",
        name="Tabular",
        schema_json=json.dumps(
            [{"key": "cap", "label": "Cap", "type": "text", "prompt": "What is the liability cap?"}]
        ),
    )
    db.add_all([f1, f2, c1, c2, table])
    db.commit()

    rows = run_tabular_fill(db, table, row_file_ids=["file-t1", "file-t2"], outstanding_only=False)
    db.commit()
    assert len(rows) == 2
    assert {r["row_index"] for r in rows} == {0, 1}
    assert {r["file_id"] for r in rows} == {"file-t1", "file-t2"}
    assert all(PLANTED in (r["field_value"] or "") or r["field_value"] == NOT_FOUND for r in rows)
    assert all(r.get("pin", {}).get("quote") for r in rows if PLANTED in (r["field_value"] or ""))

    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    assert len(stored) == 2

    # Idempotent: outstanding_only skips done cells
    again = run_tabular_fill(db, table, row_file_ids=["file-t1", "file-t2"], outstanding_only=True)
    assert all(r.get("skipped") for r in again)


def test_tabular_lease_blocks_stale_writer(db: Session) -> None:
    from donna_api.models import Chunk, File, ReviewRow
    from donna_api.review_tables import begin_tabular_lease, run_tabular_fill

    f1 = File(
        id="file-l1",
        org_id="org-1",
        matter_id="matter-1",
        filename="a.txt",
        mime="text/plain",
        byte_size=10,
        content_hash="hash-l1",
        object_key="obj-l1",
        created_by="user-1",
    )
    c1 = Chunk(
        id="ch-l1",
        matter_id="matter-1",
        file_id=f1.id,
        ordinal=0,
        locator="p1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
    )
    table = ReviewTable(
        id="rt-lease",
        matter_id="matter-1",
        name="Lease",
        schema_json=json.dumps(
            [{"key": "cap", "label": "Cap", "type": "text", "prompt": "What is the liability cap?"}]
        ),
    )
    db.add_all([f1, c1, table])
    db.commit()

    begin_tabular_lease(table.id, "A")
    # Newer Fill claims B — stale writer A must not clobber
    begin_tabular_lease(table.id, "B")
    rows = run_tabular_fill(
        db,
        table,
        row_file_ids=["file-l1"],
        outstanding_only=False,
        lease_id="A",
        claim_lease=False,
    )
    assert rows == []
    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    assert stored == []

def test_tabular_review_ui_ch3b_reshape() -> None:
    """CH3b DoD: Matter-scoped grid, Fill table, cell states, no Mike/AGPL paste."""
    ui = (
        Path(__file__).resolve().parents[2]
        / "web-next"
        / "lib"
        / "tabular-review.tsx"
    ).read_text(encoding="utf-8")
    assert "Fill table" in ui
    assert "Filling…" in ui or "Filling..." in ui
    assert "Couldn" in ui and "retry" in ui.lower()
    assert "Pick a matter and documents to start a tabular review." in ui
    assert "row_file_ids" in ui
    assert "Matter ·" in ui and "Library ·" in ui
    assert "Quote · location" in ui
    assert "export-output" in ui
    assert "outstanding_only" in ui
    assert "lease_id" in ui
    assert "open-legal-products/mike" not in ui
    assert "AGPL" in ui  # block comment only
    assert "ReviewTablesPane" not in ui  # no longer a thin wrap

