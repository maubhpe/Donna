"""cw-1 run journal: fail-closed status machine + happy path (no network)."""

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
    JournalError,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_PLANNED,
    approve_run,
    cancel_run,
    create_run,
    propose_demo_run,
    run_out,
    update_step,
)
from donna_api.models import Base, Matter, Org, User  # noqa: E402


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


def test_propose_demo_and_approve_happy_path(db: Session) -> None:
    run = propose_demo_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="Proposed plan",
    )
    db.commit()
    assert run.status == STATUS_PLANNED
    assert len(run.steps) == 3
    assert run.steps[0].label == "Research"
    out = run_out(run)
    assert "api_key" not in str(out).lower()
    assert out["created_by"] == "user-1"

    run = approve_run(db, run, execute_stub=True)
    db.commit()
    assert run.status == STATUS_COMPLETED
    assert all(s.status == STATUS_COMPLETED for s in run.steps)
    assert all(s.finished_at is not None for s in run.steps)


def test_cancel_from_planned(db: Session) -> None:
    run = create_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        title="T",
        steps=[{"label": "Research", "detail": "x"}, {"label": "Draft", "detail": "y"}],
    )
    db.commit()
    run = cancel_run(db, run, reason="stop")
    db.commit()
    assert run.status == STATUS_CANCELLED
    assert all(s.status == STATUS_CANCELLED for s in run.steps)


def test_approve_terminal_fail_closed(db: Session) -> None:
    run = propose_demo_run(
        db, matter_id="matter-1", org_id="org-1", created_by="user-1"
    )
    cancel_run(db, run)
    db.commit()
    with pytest.raises(JournalError) as exc:
        approve_run(db, run, execute_stub=True)
    assert exc.value.status_code == 400


def test_create_requires_label(db: Session) -> None:
    with pytest.raises(JournalError):
        create_run(
            db,
            matter_id="matter-1",
            org_id="org-1",
            created_by="user-1",
            steps=[{"label": "", "detail": "nope"}],
        )


def test_update_step_invalid_status_fail_closed(db: Session) -> None:
    run = create_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        steps=[{"label": "Review"}],
    )
    db.commit()
    step = run.steps[0]
    with pytest.raises(JournalError):
        update_step(db, run, step, status="not-a-status")


def test_no_secrets_in_run_out(db: Session) -> None:
    run = propose_demo_run(
        db, matter_id="matter-1", org_id="org-1", created_by="user-1"
    )
    payload = run_out(run)
    blob = str(payload).lower()
    for bad in ("password", "api_key", "secret", "token", "authorization"):
        assert bad not in blob


def test_journal_step_model_route_tags(db: Session) -> None:
    cfg = {
        "inference": {
            "base_url": "",
            "chat_model": "audit-model",
            "routes": {"draft": "draft-model", "research": "research-model"},
        },
        "egress": {"allow_public_endpoints": False, "allowlist": ["localhost"], "network_mode": "private"},
    }
    run = propose_demo_run(
        db,
        matter_id="matter-1",
        org_id="org-1",
        created_by="user-1",
        model_name="audit-model",
        config=cfg,
    )
    db.commit()
    out = run_out(run)
    routes = {s["label"]: s for s in out["steps"]}
    assert routes["Research"]["route_id"] == "research"
    assert routes["Research"]["model_id"] == "research-model"
    assert routes["Draft"]["route_id"] == "draft"
    assert routes["Draft"]["model_id"] == "draft-model"
    assert routes["Review"]["route_id"] == "review"
    assert routes["Review"]["model_id"] == "audit-model"  # falls back to chat_model / run model
    assert "api_key" not in str(out).lower()
