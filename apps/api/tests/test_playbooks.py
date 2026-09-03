"""cw-4 playbook runner + NDA starter (local, no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.journal import (  # noqa: E402
    STATUS_AWAITING_HUMAN,
    STATUS_COMPLETED,
    STATUS_PLANNED,
    approve_run,
    run_out,
)
from donna_api.models import Base, Matter, Org, User  # noqa: E402
from donna_api.playbooks import (  # noqa: E402
    get_playbook,
    load_playbooks,
    propose_playbook_run,
    resolve_slash_playbook,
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


def test_nda_starter_loaded() -> None:
    catalog = load_playbooks()
    keys = {p.key for p in catalog}
    assert "nda" in keys
    nda = get_playbook("nda")
    assert nda is not None
    assert nda.name.lower().startswith("nda")
    assert len(nda.steps) >= 3
    labels = [s.label for s in nda.steps]
    assert "Research" in labels
    assert "Review" in labels
    assert "Draft" in labels
    assert any(s.gate for s in nda.steps)


def test_slash_resolve_nda() -> None:
    assert resolve_slash_playbook("/nda").key == "nda"
    assert resolve_slash_playbook("/playbook nda").key == "nda"
    assert resolve_slash_playbook("/playbook").key == "nda"
    assert resolve_slash_playbook("plain chat") is None


def test_propose_and_approve_with_mid_run_gate(db: Session) -> None:
    pb = get_playbook("nda")
    assert pb is not None
    run = propose_playbook_run(
        db,
        playbook=pb,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="",
    )
    db.commit()
    assert run.status == STATUS_PLANNED
    assert run.playbook_key == "nda"
    assert len(run.steps) == len(pb.steps)

    # First Approve & run: non-gated steps complete; gated Draft pauses.
    run = approve_run(db, run, execute_stub=True, config={})
    db.commit()
    assert run.status == STATUS_AWAITING_HUMAN
    by_label = {s.label: s for s in run.steps}
    assert by_label["Research"].status == STATUS_COMPLETED
    assert by_label["Review"].status == STATUS_COMPLETED
    assert by_label["Draft"].status == STATUS_AWAITING_HUMAN

    out = run_out(run)
    blob = str(out).lower()
    for bad in ("password", "api_key", "secret", "token", "authorization"):
        assert bad not in blob

    # Second Approve & run: clears gate and completes.
    run = approve_run(db, run, execute_stub=True, config={})
    db.commit()
    assert run.status == STATUS_COMPLETED
    assert all(s.status == STATUS_COMPLETED for s in run.steps)


def test_alias_nondisclosure() -> None:
    pb = get_playbook("nondisclosure")
    assert pb is not None
    assert pb.key == "nda"
