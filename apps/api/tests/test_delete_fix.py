"""DELETE-FIX: Matter and Library deletes succeed with foreign keys enforced."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api import deletes, memory_model  # noqa: E402,F401
from donna_api import models as M  # noqa: E402
from donna_api.deletes import MATTER_CHILD_TABLES  # noqa: E402
from donna_api.deps import Actor  # noqa: E402
from donna_api.promote import ensure_default_collections  # noqa: E402
from donna_api.routers import libraries, matters  # noqa: E402

MemoryItem = memory_model.MemoryItem


@pytest.fixture()
def db(monkeypatch: pytest.MonkeyPatch) -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _fk(conn, _):  # same as donna_api.db for sqlite; Postgres always enforces
        conn.execute("PRAGMA foreign_keys=ON")

    M.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, future=True)()
    session.add_all(
        [
            _mk(M.Org, id="org"),
            _mk(M.User, id="u1", email="l@example.com"),
        ]
    )
    session.commit()
    removed: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(deletes, "_remove", lambda fn, db, org, keys, what: removed.append((what, keys)))
    session.removed = removed  # type: ignore[attr-defined]
    try:
        yield session
    finally:
        session.close()


def _actor(db: Session) -> Actor:
    return Actor(db.get(M.User, "u1"), ["app_admin"], True)


def _mk(model, **kw):
    """Build a row with only the given keys; fill other required columns with plain values."""
    from datetime import datetime, timezone

    from sqlalchemy import JSON, Boolean, DateTime, Float, Integer

    for col in model.__table__.columns:
        if col.key in kw or col.nullable or col.default is not None or col.server_default is not None:
            continue
        if col.primary_key and col.autoincrement is True:
            continue
        fk_targets = {fk.column.table.name for fk in col.foreign_keys}
        if "users" in fk_targets:
            kw[col.key] = "u1"
            continue
        ty = col.type
        if isinstance(ty, Boolean):
            kw[col.key] = False
        elif isinstance(ty, (Integer, Float)):
            kw[col.key] = 0
        elif isinstance(ty, DateTime):
            kw[col.key] = datetime.now(timezone.utc)
        elif isinstance(ty, JSON):
            kw[col.key] = {}
        else:
            kw[col.key] = "x"
    for col in model.__table__.columns:  # org_id everywhere it exists
        if col.key == "org_id":
            kw["org_id"] = "org"
    return model(**kw)


def _seed_matter(db: Session, mid: str) -> None:
    """One row in every table that hangs off a Matter."""
    db.add(_mk(M.Matter, id=mid, owner_id="u1"))
    db.add(_mk(M.Group, id=f"g-{mid}", name=f"G {mid}"))
    db.add(_mk(M.Workflow, id=f"w-{mid}", name=f"W {mid}"))
    db.flush()
    db.add_all(
        [
            _mk(M.File, id=f"f-{mid}", matter_id=mid, object_key=f"vault/{mid}/a.pdf"),
            _mk(M.Conversation, id=f"c-{mid}", matter_id=mid),
            _mk(M.ReviewTable, id=f"rt-{mid}", matter_id=mid),
            _mk(M.AgentTask, id=f"t-{mid}", matter_id=mid),
            _mk(M.JournalRun, id=f"j-{mid}", matter_id=mid),
            _mk(M.MatterUserShare, matter_id=mid, user_id="u1"),
            _mk(M.MatterGroupShare, matter_id=mid, group_id=f"g-{mid}"),
        ]
    )
    db.flush()
    db.add_all(
        [
            _mk(M.Chunk, file_id=f"f-{mid}", matter_id=mid),
            _mk(M.Message, id=f"msg-{mid}", conversation_id=f"c-{mid}"),
            _mk(M.ReviewRow, table_id=f"rt-{mid}", file_id=f"f-{mid}"),
            _mk(M.AgentRun, matter_id=mid, conversation_id=f"c-{mid}"),
            _mk(M.Output, matter_id=mid, object_key=f"vault/{mid}/out.docx"),
            _mk(M.TaskEvent, task_id=f"t-{mid}"),
            _mk(M.WorkflowRun, workflow_id=f"w-{mid}", matter_id=mid),
            _mk(M.JournalStep, run_id=f"j-{mid}"),
            _mk(M.PromoteProposal, matter_id=mid),
            _mk(MemoryItem, matter_id=mid),
        ]
    )
    db.flush()
    db.add(_mk(M.Citation, message_id=f"msg-{mid}", file_id=f"f-{mid}"))
    db.commit()


def _count(db: Session, model, **where) -> int:
    q = select(func.count()).select_from(model)
    for k, v in where.items():
        q = q.where(getattr(model, k) == v)
    return db.execute(q).scalar_one()


def test_every_matter_fk_table_is_purged() -> None:
    fk_tables = {
        t.name
        for t in M.Base.metadata.sorted_tables
        for fk in t.foreign_keys
        if fk.column.table.name == "matters"
    }
    assert fk_tables == MATTER_CHILD_TABLES


def test_delete_matter_removes_files_history_memory(db: Session) -> None:
    _seed_matter(db, "m1")
    _seed_matter(db, "m2")
    assert matters.delete_matter("m1", db, _actor(db)) == {"ok": True}

    assert db.get(M.Matter, "m1") is None
    for model in (M.File, M.Chunk, M.Conversation, M.ReviewTable, M.AgentRun, M.Output,
                  M.AgentTask, M.WorkflowRun, M.JournalRun, M.PromoteProposal, MemoryItem,
                  M.MatterUserShare, M.MatterGroupShare):
        assert _count(db, model, matter_id="m1") == 0, model.__tablename__
    assert _count(db, M.Message, conversation_id="c-m1") == 0
    assert _count(db, M.Citation, message_id="msg-m1") == 0
    # The other Matter is untouched.
    assert db.get(M.Matter, "m2") is not None
    assert _count(db, M.File, matter_id="m2") == 1
    assert _count(db, MemoryItem, matter_id="m2") == 1
    assert _count(db, M.Citation, message_id="msg-m2") == 1
    # Stored bytes for that Matter are queued for removal after commit.
    assert db.removed == [("matter", ["vault/m1/a.pdf", "vault/m1/out.docx"])]


def test_delete_library_removes_items_and_leaves_matters(db: Session) -> None:
    _seed_matter(db, "m1")
    cols = ensure_default_collections(db, "org")
    forms = next(c for c in cols if c.key == "forms")
    other = next(c for c in cols if c.key != "forms")
    db.add_all(
        [
            _mk(M.LibraryItem, collection_id=forms.id, object_key="library/a"),
            _mk(M.LibraryItem, collection_id=forms.id),
            _mk(M.LibraryItem, collection_id=other.id),
        ]
    )
    db.commit()

    out = libraries.delete_collection("forms", db, _actor(db))
    assert out["ok"] is True and out["deleted_items"] == 2

    assert db.get(M.LibraryCollection, forms.id) is None
    assert _count(db, M.LibraryItem, collection_id=forms.id) == 0
    assert _count(db, M.LibraryItem, collection_id=other.id) == 1
    assert _count(db, M.File, matter_id="m1") == 1
    assert db.removed == [("library", ["library/a"])]
