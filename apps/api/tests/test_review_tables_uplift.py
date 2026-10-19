"""REVIEW-TABLES UPLIFT (0.5.3): delete a Review Table; per-column Library choice persists."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api import models as M  # noqa: E402
from donna_api.deps import Actor  # noqa: E402
from donna_api.routers import review  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "liability_cap.txt").read_text(encoding="utf-8")


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _fk(conn, _):  # Postgres always enforces FKs; make sqlite match
        conn.execute("PRAGMA foreign_keys=ON")

    M.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, future=True)()
    session.add(M.Org(id="org-1", name="Firm"))
    session.add(M.User(id="u1", org_id="org-1", email="l@example.com", display_name="L", password_hash="x"))
    session.flush()
    session.add(M.Matter(id="m1", org_id="org-1", title="NDA", owner_id="u1"))
    session.flush()
    session.add(
        M.File(id="f1", org_id="org-1", matter_id="m1", filename="nda.txt", mime="text/plain",
               byte_size=len(FIXTURE), content_hash="h", object_key="k", created_by="u1")
    )
    session.flush()
    session.add(M.Chunk(id="c1", matter_id="m1", file_id="f1", ordinal=0, locator="c.1", text=FIXTURE))
    session.add(M.LibraryCollection(id="lc1", org_id="org-1", key="play", name="Playbooks"))
    session.flush()
    session.add(M.LibraryItem(id="li1", org_id="org-1", collection_id="lc1", filename="cap.txt",
                              body_text="Never accept a liability cap below $5,000,000 per claim."))
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _actor(db: Session) -> Actor:
    return Actor(db.get(M.User, "u1"), ["app_admin"], True)


def _count(db: Session, model, **where) -> int:
    q = select(func.count()).select_from(model)
    for k, v in where.items():
        q = q.where(getattr(model, k) == v)
    return db.execute(q).scalar_one()


def _create(db: Session, name: str, schema: list | None = None) -> str:
    body = review.ReviewIn(name=name, schema=schema or [])
    return review.create_table("m1", body, db, _actor(db))["table"]["id"]


def test_create_without_schema_gets_three_default_columns(db: Session) -> None:
    tid = _create(db, "Defaults")
    cols = review.get_table(tid, db, _actor(db))["table"]["columns"]
    assert [c["label"] for c in cols] == ["Extract", "Risk", "Library Compare"]
    assert all(c["library_mode"] == "none" and c["library_keys"] == [] for c in cols)


def test_delete_route_removes_table_and_rows(db: Session) -> None:
    keep = _create(db, "Keep")
    gone = _create(db, "Gone")
    for tid in (keep, gone):
        review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), {})
    assert _count(db, M.ReviewRow, table_id=gone) > 0

    out = review.delete_table(gone, db, _actor(db))
    assert out["ok"] is True and out["deleted_rows"] > 0

    assert db.get(M.ReviewTable, gone) is None
    assert _count(db, M.ReviewRow, table_id=gone) == 0
    # List (what a reload refetches) no longer has it; the other table is untouched.
    listed = [t["id"] for t in review.list_tables("m1", db, _actor(db))["tables"]]
    assert listed == [keep]
    assert _count(db, M.ReviewRow, table_id=keep) > 0
    # Matter File, chunk and Library stay.
    assert db.get(M.File, "f1") is not None and db.get(M.Chunk, "c1") is not None
    assert db.get(M.LibraryItem, "li1") is not None
    # 404 after.
    with pytest.raises(HTTPException) as exc:
        review.get_table(gone, db, _actor(db))
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        review.delete_table(gone, db, _actor(db))
    assert exc.value.status_code == 404


def test_delete_route_is_mounted() -> None:
    routes = {(r.path, tuple(sorted(r.methods or ()))) for r in review.router.routes}
    assert ("/review-tables/{table_id}", ("DELETE",)) in routes


def test_column_library_choice_persists_via_patch(db: Session) -> None:
    tid = _create(db, "Libs")
    schema = [
        {"key": "extract", "label": "Extract", "prompt": "Extract the key facts.", "library_mode": "none"},
        {"key": "risk", "label": "Risk", "prompt": "Note risks.", "library_mode": "all"},
        {"key": "library_compare", "label": "Library Compare",
         "prompt": "Highlight challenges in the matter file considering the selected Library",
         "library_mode": "some", "library_keys": ["play"]},
    ]
    review.patch_table(tid, review.ReviewPatch(schema=schema), db, _actor(db))
    db.expire_all()
    stored = json.loads(db.get(M.ReviewTable, tid).schema_json)
    assert [(c["library_mode"], c["library_keys"]) for c in stored] == [
        ("none", []),
        ("all", []),
        ("some", ["play"]),
    ]
    cols = review.get_table(tid, db, _actor(db))["table"]["columns"]
    assert cols[2]["library_mode"] == "some" and cols[2]["library_keys"] == ["play"]

    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), {})
    by_key = {r["field_key"]: r for r in run["rows"]}
    assert "verdict" not in by_key["extract"]
    assert by_key["library_compare"].get("verdict") in {"agree", "challenge", "negate"}
    assert by_key["library_compare"]["library_item_id"] == "li1"
    assert run["library_cell_count"] >= 1


def test_run_accepts_legacy_per_file_compare_payload(db: Session) -> None:
    tid = _create(db, "Legacy")
    body = review.RunIn(matter_file_ids=["f1"], library_compare_by_file={"f1": "li1"})
    run = review.run_table(tid, body, db, _actor(db), {})
    assert all(r["row_kind"] == "source" for r in run["rows"])
    assert run["compare_row_count"] == 0


# --- T1b: Library Compare runs on the model; fallback says so; Library cites carry a page ----

PLAYBOOK_P1 = "Firm playbook for confidentiality agreements."
PLAYBOOK_P2 = "Never accept a liability cap below $5,000,000 per claim."


def _two_page_pdf(page1: str, page2: str) -> bytes:
    """Tiny valid PDF with one text line per page (pypdf can read it)."""
    objs: list[bytes] = []

    def add(body: str) -> int:
        objs.append(body.encode("latin-1"))
        return len(objs)

    font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    contents = []
    for text in (page1, page2):
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({esc}) Tj ET"
        contents.append(add(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"))
    pages_id = len(objs) + 3
    page_ids = [
        add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {c} 0 R >>")
        for c in contents
    ]
    add(f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {len(page_ids)} >>")
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


MODEL_CFG = {
    "inference": {"base_url": "http://127.0.0.1:11434/v1", "routes": {"review": "local-review"}},
    "egress": {"allowlist": ["127.0.0.1", "localhost"], "allow_public_endpoints": False, "network_mode": "private"},
}


@pytest.fixture()
def pdf_library(db: Session, monkeypatch: pytest.MonkeyPatch) -> str:
    """Replace the text-only Library doc with a stored 2-page PDF (bytes served locally)."""
    from donna_api import library_store
    from donna_api.ingest.text import text_from_bytes

    data = _two_page_pdf(PLAYBOOK_P1, PLAYBOOK_P2)
    item = db.get(M.LibraryItem, "li1")
    item.filename = "cap-playbook.pdf"
    item.mime = "application/pdf"
    item.object_key = "library/cap-playbook.pdf"
    item.body_text = text_from_bytes("cap-playbook.pdf", "application/pdf", data, prefer_docling=False)
    db.commit()
    monkeypatch.setattr(library_store, "read_library_item_bytes", lambda db, config, it: data)
    from donna_api.ingest import pipeline

    real = pipeline.ingest_bytes
    monkeypatch.setattr(pipeline, "ingest_bytes", lambda n, m, d, prefer_docling=True: real(n, m, d, prefer_docling=False))
    assert PLAYBOOK_P2 in item.body_text
    return item.id


def _lc_table(db: Session) -> str:
    tid = _create(db, "LC")
    cols = review.get_table(tid, db, _actor(db))["table"]["columns"]
    for c in cols:
        if c["key"] == "library_compare":
            c["library_mode"] = "some"
            c["library_keys"] = ["play"]
    review.patch_table(tid, review.ReviewPatch(schema=cols), db, _actor(db))
    return tid


def test_library_compare_model_path_verified_quotes_and_library_page(db, pdf_library, monkeypatch) -> None:
    from donna_api import llm

    seen: dict = {}

    def fake_complete_chat(**kw):
        seen.update(kw)
        return json.dumps(
            {
                "findings": [
                    {
                        "verdict": "challenge",
                        "finding": "The matter cap is below the firm minimum.",
                        "matter_quote": "The liability cap is $1,000,000 per claim.",
                        "library_doc": "L1",
                        "library_quote": PLAYBOOK_P2,
                    },
                    {   # invented quotes on both sides → dropped, never shown
                        "verdict": "agree",
                        "finding": "Made up.",
                        "matter_quote": "The cap is unlimited.",
                        "library_doc": "L1",
                        "library_quote": "Unlimited caps are fine (page 9).",
                    },
                ]
            }
        )

    monkeypatch.setattr(llm, "complete_chat", fake_complete_chat)
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), MODEL_CFG)
    cell = next(r for r in run["rows"] if r["field_key"] == "library_compare")

    # The model got the column instruction and the selected Library text, on the review route.
    user_msg = seen["messages"][-1]["content"]
    assert "Highlight challenges in the matter file considering the selected Library" in user_msg
    assert PLAYBOOK_P2 in user_msg and "[L1]" in user_msg
    assert seen["task_class"] == "review" and seen["base_url"].startswith("http://127.0.0.1")

    pin = cell["pin"]
    assert pin["answered_by"] == "model" and "note" not in pin
    assert cell["verdict"] == "challenge"
    assert pin["matter_quote"] == "The liability cap is $1,000,000 per claim."
    assert pin["library_quote"] == PLAYBOOK_P2
    assert pin["matter_place"] == "nda.txt · Section 1"
    assert pin["library_place"] == "Library · Playbooks · cap-playbook.pdf · Page 2"
    assert len(pin["findings"]) == 1  # invented finding dropped
    assert "unlimited" not in cell["field_value"].lower()
    # The model's own sentence is never shown (it cannot be checked against a source).
    assert "below the firm minimum" not in cell["field_value"]
    assert "finding" not in pin["findings"][0]
    assert "(no cite)" not in cell["field_value"]
    assert "Matched by shared wording" not in cell["field_value"]
    print("SAMPLE_MODEL_CELL:", cell["field_value"])

    # Reload keeps both cited sides (with the Library page).
    got = review.get_table(tid, db, _actor(db))["table"]["rows"]
    lc = next(r for r in got if r["field_key"] == "library_compare")
    assert lc["pin"]["library_place"] == "Library · Playbooks · cap-playbook.pdf · Page 2"
    assert lc["pin"]["matter_quote"] == pin["matter_quote"]


def test_library_compare_model_unverifiable_answer_shows_nothing(db, monkeypatch) -> None:
    from donna_api import llm

    monkeypatch.setattr(
        llm,
        "complete_chat",
        lambda **kw: '{"findings":[{"verdict":"agree","matter_quote":"Not in the file.","library_doc":"L1","library_quote":"Nor here."}]}',
    )
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), MODEL_CFG)
    cell = next(r for r in run["rows"] if r["field_key"] == "library_compare")
    assert cell["field_value"] == "not found"
    assert cell["pin"]["matter_quote"] == "" and cell["pin"]["library_quote"] == ""


def test_library_compare_fallback_without_model_says_so(db, pdf_library) -> None:
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), {})
    cell = next(r for r in run["rows"] if r["field_key"] == "library_compare")
    assert cell["field_value"].endswith("Matched by shared wording; no model was available for this column.")
    assert cell["pin"]["answered_by"] == "shared_wording"
    assert cell["pin"]["library_quote"] == PLAYBOOK_P2
    assert cell["pin"]["library_place"].endswith("· Page 2")
    for jargon in ("SPDX", "route", "base_url", "RAG", "chunk"):
        assert jargon not in cell["field_value"]


def test_library_compare_model_unreachable_falls_back_plainly(db, monkeypatch) -> None:
    from donna_api import llm

    def boom(**kw):
        raise RuntimeError("model call failed: connection refused")

    monkeypatch.setattr(llm, "complete_chat", boom)
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), MODEL_CFG)
    cell = next(r for r in run["rows"] if r["field_key"] == "library_compare")
    assert cell["field_value"].endswith("Matched by shared wording; the model could not be reached for this column.")
    assert "connection refused" not in cell["field_value"]


# --- RT-WARN-1: a Library Compare finding shows only when BOTH quotes verify ----------------

GOOD_MATTER = "The liability cap is $1,000,000 per claim."


def _lc_run_with(db, monkeypatch, findings: list[dict]) -> dict:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat", lambda **kw: json.dumps({"findings": findings}))
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), MODEL_CFG)
    return next(r for r in run["rows"] if r["field_key"] == "library_compare")


def _assert_plain_cell(cell: dict) -> None:
    assert cell["field_value"] == "not found"
    pin = cell["pin"]
    assert pin["matter_quote"] == "" and pin["library_quote"] == ""
    assert pin["findings"] == []
    assert pin["note"] == "The model's answer could not be matched to the sources, so nothing is shown."


def test_rt_warn1_matter_quote_fails_drops_finding(db, pdf_library, monkeypatch) -> None:
    cell = _lc_run_with(db, monkeypatch, [
        {"verdict": "challenge", "finding": "Unchecked model prose.",
         "matter_quote": "The cap is unlimited.", "library_doc": "L1", "library_quote": PLAYBOOK_P2},
    ])
    _assert_plain_cell(cell)
    assert "Unchecked model prose" not in json.dumps(cell)
    assert PLAYBOOK_P2 not in cell["field_value"]


def test_rt_warn1_library_quote_fails_drops_finding(db, pdf_library, monkeypatch) -> None:
    cell = _lc_run_with(db, monkeypatch, [
        {"verdict": "challenge", "finding": "Unchecked model prose.",
         "matter_quote": GOOD_MATTER, "library_doc": "L1", "library_quote": "Caps may be waived (page 9)."},
    ])
    _assert_plain_cell(cell)
    assert "(no cite)" not in cell["field_value"]
    assert "Unchecked model prose" not in json.dumps(cell)
    assert GOOD_MATTER not in cell["field_value"]


def test_rt_warn1_mix_keeps_only_two_sided_finding(db, pdf_library, monkeypatch) -> None:
    cell = _lc_run_with(db, monkeypatch, [
        {"verdict": "agree", "finding": "One-sided A.",
         "matter_quote": GOOD_MATTER, "library_doc": "L1", "library_quote": "Not in the playbook."},
        {"verdict": "negate", "finding": "Two-sided B.",
         "matter_quote": GOOD_MATTER, "library_doc": "L1", "library_quote": PLAYBOOK_P2},
        {"verdict": "challenge", "finding": "One-sided C.",
         "matter_quote": "Invented matter text.", "library_doc": "L1", "library_quote": PLAYBOOK_P1},
    ])
    value = cell["field_value"]
    assert value == (
        f"negate — Matter: «{GOOD_MATTER}» (nda.txt · Section 1) — "
        f"Library: «{PLAYBOOK_P2}» (Library · Playbooks · cap-playbook.pdf · Page 2)"
    )
    assert len(cell["pin"]["findings"]) == 1
    assert cell["verdict"] == "negate"
    blob = json.dumps(cell)
    for prose in ("One-sided A", "Two-sided B", "One-sided C", "Invented matter text", "(no cite)"):
        assert prose not in blob


def test_rt_warn1_all_dropped_gives_plain_cell(db, pdf_library, monkeypatch) -> None:
    cell = _lc_run_with(db, monkeypatch, [
        {"verdict": "agree", "matter_quote": GOOD_MATTER, "library_doc": "L1", "library_quote": "Nope."},
        {"verdict": "agree", "matter_quote": "Nope.", "library_doc": "L1", "library_quote": PLAYBOOK_P2},
    ])
    _assert_plain_cell(cell)


def test_rt_warn1_fallback_never_one_sided(db, monkeypatch) -> None:
    """Word-overlap fallback: a Matter hit the Library cannot confirm is not shown one-sided."""
    from donna_api import review_tables as rt

    def one_sided(question, text, libs):
        return (
            {"answer": GOOD_MATTER, "quote": GOOD_MATTER, "verified": True},
            {"answer": "not found", "quote": "", "verified": False},
            None,
        )

    monkeypatch.setattr(rt, "_library_cell", one_sided)
    tid = _lc_table(db)
    run = review.run_table(tid, review.RunIn(matter_file_ids=["f1"]), db, _actor(db), {})
    cell = next(r for r in run["rows"] if r["field_key"] == "library_compare")
    assert cell["field_value"] == "not found"
    assert "(no cite)" not in cell["field_value"]
    assert cell["pin"]["matter_quote"] == "" and cell["pin"]["library_quote"] == ""
    assert cell["pin"]["answered_by"] == "shared_wording"
