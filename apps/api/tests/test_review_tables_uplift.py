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
