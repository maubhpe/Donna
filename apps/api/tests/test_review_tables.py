"""Review Tables: Matter-primary source rows + optional Library compare; export → Outputs."""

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
from donna_api.models import Base, Chunk, File, Matter, Org, Output, ReviewTable, User  # noqa: E402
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
    assert any(isinstance(item, dict) and item.get("pin") for item in rows)
    cited = next(item for item in rows if isinstance(item, dict) and item.get("pin"))
    assert cited["pin"].get("file_id") == "file-1" or cited.get("file_id") == "file-1"
    assert cited["pin"].get("quote") or cited["pin"].get("snippet")


def test_active_review_router_uses_matter_primary_runner() -> None:
    src = (Path(__file__).resolve().parents[1] / "donna_api" / "routers" / "review.py").read_text(
        encoding="utf-8"
    )
    assert "run_review_stub" not in src
    assert "run_review_table" in src
    assert "matter_file_ids" in src
    assert "library_compare_by_file" in src
    assert "persist_xlsx_to_matter_outputs" in src
    assert "run_tabular_fill" not in src
    assert "@router.patch" in src


def test_run_review_table_one_source_row_per_matter_file(db: Session) -> None:
    """Matter-primary: each selected Matter File → one source row (not enrich merge)."""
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
        text="Schedule of parties and signature blocks only.",
        char_start=0,
        char_end=46,
    )
    db.add_all([other, chunk])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        matter_file_ids=["file-1", "file-2"],
    )
    assert len(rows) == 2  # one column × two source files
    assert {r["file_id"] for r in rows} == {"file-1", "file-2"}
    assert {r["row_index"] for r in rows} == {0, 1}
    assert all(r["row_kind"] == "source" for r in rows)
    # file-1 has the planted answer; file-2 should be no-cite
    by_file = {r["file_id"]: r for r in rows}
    assert "$1,000,000" in (by_file["file-1"]["field_value"] or "") or PLANTED in (
        by_file["file-1"]["field_value"] or ""
    )
    assert by_file["file-2"]["field_value"] == NOT_FOUND
    assert "nda.txt" in (by_file["file-1"]["locator"] or "").lower() or "Section" in (
        by_file["file-1"]["locator"] or ""
    )
    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    assert len(stored) == 2


def test_run_review_table_library_compare_row(db: Session) -> None:
    """Optional ≤1 Library compare → agree/challenge/negate with dual-side quotes."""
    from donna_api.models import LibraryCollection, LibraryItem
    from donna_api.review_tables import run_review_table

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
    db.add_all([coll, item])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        matter_file_ids=["file-1"],
        library_compare_by_file={"file-1": "lib-item-1"},
    )
    assert len(rows) == 2
    source = next(r for r in rows if r["row_kind"] == "source")
    compare = next(r for r in rows if r["row_kind"] == "compare")
    assert source["file_id"] == "file-1"
    assert compare["file_id"] == "file-1"
    assert compare["library_item_id"] == "lib-item-1"
    assert compare["verdict"] == "agree"
    assert "agree" in (compare["field_value"] or "").lower()
    assert "Matter:" in (compare["field_value"] or "")
    assert "Library:" in (compare["field_value"] or "")
    assert compare["locator"].startswith("Compare ·")
    pin = compare.get("pin") or {}
    assert pin.get("matter_quote")
    assert pin.get("library_quote")
    assert pin.get("matter_place")
    assert pin.get("library_place")
    assert PLANTED in pin["matter_quote"] or "$1,000,000" in pin["matter_quote"]


def test_table_out_pin_keeps_dual_compare_sides(db: Session) -> None:
    """GET/detail rebuilds pin with Matter/Library quote+place from Compare answer."""
    from donna_api.models import LibraryCollection, LibraryItem, ReviewRow
    from donna_api.review_tables import run_review_table, table_out

    coll = LibraryCollection(id="coll-out", org_id="org-1", key="forms-out", name="Forms")
    item = LibraryItem(
        id="lib-item-out",
        org_id="org-1",
        collection_id=coll.id,
        title="Cap schedule",
        filename="cap-out.txt",
        body_text=FIXTURE,
        summary=FIXTURE[:80],
    )
    db.add_all([coll, item])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        matter_file_ids=["file-1"],
        library_compare_by_file={"file-1": "lib-item-out"},
    )
    db.commit()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).order_by(ReviewRow.row_index).all()
    payload = table_out(table, rows)
    compare = next(r for r in payload["rows"] if r["row_kind"] == "compare")
    pin = compare["pin"]
    assert "matter_quote" in pin and "library_quote" in pin
    assert "matter_place" in pin and "library_place" in pin
    assert pin["matter_quote"] or pin["library_quote"]
    source = next(r for r in payload["rows"] if r["row_kind"] == "source")
    assert source.get("pin") and (source["pin"].get("file_id") or source["file_id"])


def test_run_review_table_compare_challenge_when_library_differs(db: Session) -> None:
    from donna_api.models import LibraryCollection, LibraryItem
    from donna_api.review_tables import run_review_table

    coll = LibraryCollection(id="coll-2", org_id="org-1", key="play", name="Playbooks")
    item = LibraryItem(
        id="lib-item-2",
        org_id="org-1",
        collection_id=coll.id,
        title="Other cap",
        filename="other-cap.txt",
        body_text="The liability cap is $50,000 per claim under the schedule.",
        summary="alt cap",
    )
    db.add_all([coll, item])
    db.commit()
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        matter_file_ids=["file-1"],
        library_compare_by_file={"file-1": "lib:lib-item-2"},
    )
    compare = next(r for r in rows if r["row_kind"] == "compare")
    assert compare["verdict"] in {"challenge", "negate"}
    assert "Matter:" in (compare["field_value"] or "")
    assert "Library:" in (compare["field_value"] or "")


def test_run_review_table_legacy_primary_is_one_matter_file(db: Session) -> None:
    """Legacy primary_file_id selects that Matter File only (no correlate enrich)."""
    from donna_api.models import Chunk, File
    from donna_api.review_tables import run_review_table

    other = File(
        id="file-x",
        org_id="org-1",
        matter_id="matter-1",
        filename="other.txt",
        mime="text/plain",
        byte_size=3,
        content_hash="hash-x",
        object_key="obj-x",
        created_by="user-1",
    )
    chunk = Chunk(
        id="chunk-x",
        matter_id="matter-1",
        file_id=other.id,
        ordinal=0,
        locator="c.1",
        text=FIXTURE,
        char_start=0,
        char_end=len(FIXTURE),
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
        correlate_file_ids=["file-x"],  # ignored — enrich retired
    )
    assert len(rows) == 1
    assert rows[0]["file_id"] == "file-1"
    assert rows[0]["row_kind"] == "source"


def test_review_tables_ui_skills_only_matter_primary() -> None:
    """User binds are Skills / instruction only — no System Tool · labels; Matter-primary."""
    ui = (
        Path(__file__).resolve().parents[2]
        / "web-next"
        / "lib"
        / "review-tables.tsx"
    ).read_text(encoding="utf-8")
    assert "buildActionOptions" in ui
    assert "Tool ·" not in ui
    assert "Skill ·" not in ui
    assert "matter_file_ids" in ui
    assert "library_compare_by_file" in ui
    assert "isNoCiteValue" in ui or "review-no-cite" in ui
    assert "review-cite-cell" in ui
    assert "openCiteCell" in ui or "loadCitationSpan" in ui
    assert "matter_quote" in ui or "isDualCitePin" in ui
    assert "formatPlaceLabel" in ui
    assert "matter vault" not in ui.lower()
    assert "primary_file_id" not in ui
    assert "correlate_file_ids" not in ui
    assert '["cite_sources"' not in ui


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


def test_export_persists_to_matter_outputs(db: Session) -> None:
    from donna_api.models import ReviewRow
    from donna_api.review_tables import (
        export_table_xlsx,
        persist_xlsx_to_matter_outputs,
        run_review_table,
    )

    table = db.get(ReviewTable, "table-1")
    assert table is not None
    run_review_table(db, table, config={"inference": {"base_url": ""}, "paths": {"data": "/tmp/donna-rt-test"}})
    db.flush()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    data = export_table_xlsx(table, rows)
    out = persist_xlsx_to_matter_outputs(
        db,
        matter_id=table.matter_id,
        filename="NDA review.xlsx",
        data=data,
        actor_id="user-1",
        config={"paths": {"data": "/tmp/donna-rt-test"}},
    )
    db.commit()
    stored = db.get(Output, out.id)
    assert stored is not None
    assert stored.matter_id == "matter-1"
    assert stored.filename.endswith(".xlsx")
    assert stored.mime.startswith("application/vnd.openxmlformats")
    assert stored.byte_size == len(data)
    assert (stored.object_key or "").startswith("local:") or stored.byte_size > 0


def test_compare_skill_pack_on_disk() -> None:
    skill = REPO / "skills" / "firm-compare" / "SKILL.md"
    assert skill.is_file()
    body = skill.read_text(encoding="utf-8")
    assert "agree" in body.lower()
    assert "challenge" in body.lower()
    assert "negate" in body.lower()
    assert "scope: firm" in body


def test_human_place_label_page_section() -> None:
    from donna_api.review_tables import human_place_label

    assert human_place_label("nda.txt", "c.1") == "nda.txt · Section 1"
    assert human_place_label("brief.pdf", "p.12") == "brief.pdf · Page 12"
