"""cw-6 workforce mode: opt-in only, specialist journal steps, mid-run gate (no network)."""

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
    propose_demo_run,
    run_out,
)
from donna_api.models import Base, Matter, Org, User  # noqa: E402
from donna_api.workforce import (  # noqa: E402
    WORKFORCE_ROLES,
    is_workforce_enabled,
    propose_workforce_run,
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


def test_fail_closed_opt_in() -> None:
    assert is_workforce_enabled(True) is True
    assert is_workforce_enabled(False) is False
    assert is_workforce_enabled(None) is False


def test_single_agent_default_unchanged(db: Session) -> None:
    run = propose_demo_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="Proposed plan",
    )
    db.commit()
    assert run.workforce_mode is False
    assert len(run.steps) == 3
    labels = [s.label for s in run.steps]
    assert labels == ["Research", "Review", "Draft"]
    out = run_out(run)
    assert out["workforce_mode"] is False


def test_workforce_propose_role_titles(db: Session) -> None:
    run = propose_workforce_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="Workforce plan",
    )
    db.commit()
    assert run.workforce_mode is True
    assert run.status == STATUS_PLANNED
    labels = [s.label for s in sorted(run.steps, key=lambda x: x.ordinal)]
    expected = [r["label"] for r in WORKFORCE_ROLES]
    assert labels == expected
    for name in ("Coordinate", "Ingest", "Research", "Draft", "Challenge", "Review", "Playbook"):
        assert name in labels
    # Job titles only — no bot DM vocabulary in labels
    blob = " ".join(labels).lower()
    assert "bot" not in blob
    assert "agent-" not in blob
    out = run_out(run)
    assert out["workforce_mode"] is True
    for bad in ("password", "api_key", "secret", "token", "authorization"):
        assert bad not in str(out).lower()


def test_workforce_approve_mid_run_gate(db: Session) -> None:
    run = propose_workforce_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
    )
    db.commit()

    run = approve_run(db, run, execute_stub=True, config={})
    db.commit()
    assert run.status == STATUS_AWAITING_HUMAN
    by_label = {s.label: s for s in run.steps}
    assert by_label["Coordinate"].status == STATUS_COMPLETED
    assert by_label["Ingest"].status == STATUS_COMPLETED
    assert by_label["Research"].status == STATUS_COMPLETED
    assert by_label["Draft"].status == STATUS_COMPLETED
    assert by_label["Challenge"].status == STATUS_COMPLETED
    assert by_label["Review"].status == STATUS_AWAITING_HUMAN
    assert by_label["Playbook"].status in {STATUS_PLANNED, "approved"}

    # Second Approve & run clears Review gate and finishes Playbook.
    run = approve_run(db, run, execute_stub=True, config={})
    db.commit()
    assert run.status == STATUS_COMPLETED
    assert all(s.status == STATUS_COMPLETED for s in run.steps)
