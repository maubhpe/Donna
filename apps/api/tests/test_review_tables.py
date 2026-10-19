"""Review Tables: Matter-primary source rows; per-column Library choice; export → Outputs."""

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
    assert "persist_xlsx_to_matter_outputs" in src
    assert '@router.delete("/review-tables/{table_id}")' in src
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


def _lib(db: Session, coll_id: str, key: str, name: str, item_id: str, filename: str, body: str) -> None:
    from donna_api.models import LibraryCollection, LibraryItem

    if db.get(LibraryCollection, coll_id) is None:
        db.add(LibraryCollection(id=coll_id, org_id="org-1", key=key, name=name))
    db.add(
        LibraryItem(
            id=item_id,
            org_id="org-1",
            collection_id=coll_id,
            title=filename,
            filename=filename,
            body_text=body,
            summary=body[:80],
        )
    )
    db.commit()


def _set_cols(db: Session, cols: list[dict]) -> ReviewTable:
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    table.schema_json = json.dumps(parse_schema(cols))
    db.commit()
    return table


def test_legacy_per_file_compare_payload_is_ignored(db: Session) -> None:
    """Pre-0.5.3 library_compare_by_file no longer adds a compare row (and does not crash)."""
    from donna_api.review_tables import run_review_table

    _lib(db, "coll-1", "forms", "Forms", "lib-item-1", "cap.txt", FIXTURE)
    table = db.get(ReviewTable, "table-1")
    assert table is not None
    rows = run_review_table(
        db,
        table,
        config={"inference": {"base_url": ""}},
        matter_file_ids=["file-1"],
        library_compare_by_file={"file-1": "lib-item-1"},
    )
    assert len(rows) == 1
    assert rows[0]["row_kind"] == "source"
    assert "verdict" not in rows[0]


def test_legacy_stored_compare_rows_hidden_on_read(db: Session) -> None:
    """Old saved per-file compare rows are hidden on GET, not migrated, never crash."""
    from donna_api.models import ReviewRow
    from donna_api.review_tables import table_out

    table = db.get(ReviewTable, "table-1")
    assert table is not None
    db.add_all(
        [
            ReviewRow(table_id=table.id, file_id="file-1", row_index=0, field_key="liability_cap",
                      field_value="x", locator="nda.txt · Section 1"),
            ReviewRow(table_id=table.id, file_id="file-1", row_index=1, field_key="liability_cap",
                      field_value="agree — Matter: «a» (nda.txt) — Library: «a» (Library · cap.txt)",
                      locator="Compare ·nda.txt vs cap.txt"),
        ]
    )
    # Old schema without any library fields still parses (defaults to None).
    table.schema_json = json.dumps([{"key": "liability_cap", "label": "Liability cap", "prompt": "cap"}])
    db.commit()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    payload = table_out(table, rows)
    assert [r["row_kind"] for r in payload["rows"]] == ["source"]
    assert payload["columns"][0]["library_mode"] == "none"
    assert payload["columns"][0]["library_keys"] == []


def test_parse_schema_library_choice_normalised() -> None:
    cols = parse_schema(
        [
            {"key": "a", "label": "A", "library_mode": "ALL", "library_keys": ["x"]},
            {"key": "b", "label": "B", "library_mode": "some", "library_keys": ["forms", "", "forms", "play"]},
            {"key": "c", "label": "C"},
            {"key": "d", "label": "D", "library_mode": "bogus", "library_keys": ["x"]},
        ]
    )
    assert (cols[0]["library_mode"], cols[0]["library_keys"]) == ("all", [])
    assert (cols[1]["library_mode"], cols[1]["library_keys"]) == ("some", ["forms", "play"])
    assert (cols[2]["library_mode"], cols[2]["library_keys"]) == ("none", [])
    assert (cols[3]["library_mode"], cols[3]["library_keys"]) == ("none", [])


def test_default_columns_include_library_compare() -> None:
    from donna_api.review_tables import DEFAULT_COLUMNS, LIBRARY_COMPARE_PROMPT

    cols = parse_schema(DEFAULT_COLUMNS)
    assert [c["label"] for c in cols] == ["Extract", "Risk", "Library Compare"]
    lc = cols[2]
    assert lc["prompt"] == "Highlight challenges in the matter file considering the selected Library"
    assert lc["prompt"] == LIBRARY_COMPARE_PROMPT
    assert "skill_id" not in lc and "skill_slug" not in lc
    assert all(c["library_mode"] == "none" for c in cols)


def test_column_library_none_is_plain_cited_extract(db: Session) -> None:
    from donna_api.review_tables import run_review_table

    _lib(db, "coll-1", "forms", "Forms", "lib-item-1", "cap.txt", FIXTURE)
    table = _set_cols(db, [{"key": "cap", "label": "Cap", "prompt": "What is the liability cap?"}])
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    assert len(rows) == 1
    assert PLANTED in rows[0]["field_value"]
    assert "verdict" not in rows[0]
    pin = rows[0]["pin"]
    # Place comes from the chunk that holds the quote; offsets are chunk-relative.
    assert pin["chunk_id"] == "chunk-1"
    assert pin["locator"] == "nda.txt · Section 1"
    assert FIXTURE[pin["start"]:pin["end"]] == pin["quote"]


def test_column_library_some_uses_only_chosen_libraries(db: Session) -> None:
    from donna_api.review_tables import run_review_table

    _lib(db, "coll-1", "forms", "Forms", "lib-forms", "cap.txt", FIXTURE)
    _lib(db, "coll-2", "play", "Playbooks", "lib-play", "other-cap.txt",
         "The liability cap is $50,000 per claim under the schedule.")
    table = _set_cols(
        db,
        [{"key": "cap", "label": "Cap", "prompt": "What is the liability cap?",
          "library_mode": "some", "library_keys": ["play"]}],
    )
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    assert len(rows) == 1
    cell = rows[0]
    assert cell["row_kind"] == "source"
    assert cell["library_item_id"] == "lib-play"
    assert cell["verdict"] in {"challenge", "negate"}
    assert "$50,000" in cell["pin"]["library_quote"]
    assert "Playbooks · other-cap.txt" in cell["pin"]["library_place"]


def test_column_library_all_reads_every_library(db: Session) -> None:
    from donna_api.review_tables import run_review_table

    _lib(db, "coll-1", "forms", "Forms", "lib-forms", "cap.txt", FIXTURE)
    table = _set_cols(
        db,
        [{"key": "cap", "label": "Cap", "prompt": "What is the liability cap?", "library_mode": "all"}],
    )
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    assert rows[0]["verdict"] == "agree"
    assert rows[0]["library_item_id"] == "lib-forms"


def test_library_compare_column_yields_verified_citations(db: Session) -> None:
    """Library Compare (default instruction, no Skill) with a selected Library → cited cell.

    Both quotes exist verbatim in their sources; the Matter place is the real chunk
    holding the quote and the Library place names the chosen Library document.
    """
    from donna_api.models import ReviewRow
    from donna_api.review_tables import (
        DEFAULT_COLUMNS,
        LIBRARY_COMPARE_KEY,
        run_review_table,
        table_out,
    )

    library_text = (
        "Firm playbook. Never accept a liability cap below $5,000,000 per claim. "
        "Governing law should be the firm's home state."
    )
    _lib(db, "coll-2", "play", "Playbooks", "lib-play", "cap-playbook.txt", library_text)
    cols = [dict(c) for c in DEFAULT_COLUMNS]
    for c in cols:
        if c["key"] == LIBRARY_COMPARE_KEY:
            c["library_mode"] = "some"
            c["library_keys"] = ["play"]
    table = _set_cols(db, cols)
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    cell = next(r for r in rows if r["field_key"] == LIBRARY_COMPARE_KEY)
    assert cell["verdict"] in {"agree", "challenge", "negate"}
    pin = cell["pin"]
    assert pin["matter_quote"] and verify_span(FIXTURE, pin["matter_quote"])
    assert pin["library_quote"] and verify_span(library_text, pin["library_quote"])
    assert "liability cap" in pin["matter_quote"].lower()
    assert pin["matter_place"] == "nda.txt · Section 1"
    assert pin["library_place"] == "Library · Playbooks · cap-playbook.txt"
    assert pin["chunk_id"] == "chunk-1"
    assert FIXTURE[pin["start"]:pin["end"]] == pin["matter_quote"]
    assert cell["library_item_id"] == "lib-play"
    # Columns without a Library stay plain extracts (no verdict).
    others = [r for r in rows if r["field_key"] != LIBRARY_COMPARE_KEY]
    assert others and all("verdict" not in r for r in others)

    # Reload (GET) keeps both sides of the citation.
    db.commit()
    stored = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).order_by(ReviewRow.row_index).all()
    payload = table_out(table, stored)
    got = next(r for r in payload["rows"] if r["field_key"] == LIBRARY_COMPARE_KEY)
    assert got["row_kind"] == "source"
    assert got["pin"]["matter_quote"] == pin["matter_quote"]
    assert got["pin"]["library_quote"] == pin["library_quote"]
    assert got["pin"]["library_place"] == pin["library_place"]


def test_library_compare_without_library_is_no_cite(db: Session) -> None:
    """Default Library: None — the compare instruction alone invents nothing."""
    from donna_api.review_tables import DEFAULT_COLUMNS, LIBRARY_COMPARE_KEY, run_review_table

    table = _set_cols(db, [dict(c) for c in DEFAULT_COLUMNS])
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    cell = next(r for r in rows if r["field_key"] == LIBRARY_COMPARE_KEY)
    assert "verdict" not in cell
    if cell["field_value"] != NOT_FOUND:
        assert verify_span(FIXTURE, cell["pin"]["quote"])


def test_library_selection_is_org_scoped(db: Session) -> None:
    from donna_api.models import LibraryCollection, LibraryItem
    from donna_api.review_tables import run_review_table

    db.add(LibraryCollection(id="coll-x", org_id="org-other", key="play", name="Other firm"))
    db.add(LibraryItem(id="lib-x", org_id="org-other", collection_id="coll-x", filename="x.txt",
                       body_text="The liability cap is $1 per claim."))
    db.commit()
    table = _set_cols(
        db,
        [{"key": "cap", "label": "Cap", "prompt": "What is the liability cap?", "library_mode": "all"}],
    )
    rows = run_review_table(db, table, matter_file_ids=["file-1"])
    assert "verdict" not in rows[0]  # no Library of this firm → plain extract
    assert PLANTED in rows[0]["field_value"]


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
    # 0.5.3: per-file Library compare picker retired; Library is chosen per column.
    assert "library_compare_by_file" not in ui
    assert "Each selected Matter File becomes one source row" not in ui
    assert "library_mode" in ui and "ColumnLibraryControl" in ui
    assert "LibraryChecklist" in ui  # shared picker, not a new one
    assert "Library Compare" in ui
    assert "Highlight challenges in the matter file considering the selected Library" in ui
    assert "ConfirmDeleteTile" in ui
    assert "method: \"DELETE\"" in ui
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
