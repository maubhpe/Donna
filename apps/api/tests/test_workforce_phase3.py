"""Phase 3 API: parallel plan shape + challenger (no GPU)."""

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

from donna_api.models import Agent, Base, Matter, Org, User  # noqa: E402
from donna_api.orchestrate import make_plan, plan_from_request  # noqa: E402
from donna_api.workers import WORKER_TYPES, execute_specialist_turn  # noqa: E402
from donna_api.models import AgentTask  # noqa: E402
from donna_harness.challenger import challenge_draft  # noqa: E402
from donna_harness.graphs.workforce import plan_steps_to_waves, run_workforce  # noqa: E402
from donna_harness.plan import Plan, PlanStep  # noqa: E402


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
    for name, wtype in [
        ("Retriever", "retriever"),
        ("Reviewer", "reviewer"),
        ("Challenger", "challenger"),
        ("Drafter", "drafter"),
        ("Tabular Extractor", "tabular_extractor"),
        ("Researcher", "researcher"),
    ]:
        session.add(
            Agent(
                id=f"agent-{wtype}",
                org_id=org.id,
                name=name,
                kind="worker",
                worker_type=wtype,
                enabled=True,
                idle=False,
            )
        )
    session.add(
        Agent(
            id="agent-cos",
            org_id=org.id,
            name="Chief of Staff",
            kind="chief_of_staff",
            enabled=True,
            idle=False,
        )
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_worker_types_include_challenger() -> None:
    assert "challenger" in WORKER_TYPES
    assert "tabular_extractor" in WORKER_TYPES


def test_plan_parallel_retriever_reviewer(db: Session) -> None:
    plan = make_plan(
        db,
        "org-1",
        "Review this NDA and draft counsel notes",
        {},
    )
    by = {s.worker_type: s for s in plan.steps}
    assert by["retriever"].order == by["reviewer"].order == 0
    assert by["drafter"].order == 1
    assert by["challenger"].order == 2
    waves = plan_steps_to_waves(plan.steps)
    assert {s["worker_type"] for s in waves[0]} == {"retriever", "reviewer"}


def test_challenger_specialist_turn(db: Session) -> None:
    import json

    task = AgentTask(
        matter_id="matter-1",
        worker_type="challenger",
        worker_id="agent-challenger",
        instruction="unused",
        status="queued",
        payload_json=json.dumps(
            {
                "draft_text": "Cited holds [1]. Unverified damages claim without support.",
                "challenge_mode": "flag",
                "tools": ["cite"],
            }
        ),
    )
    db.add(task)
    db.flush()
    result, events = execute_specialist_turn(db, {}, task)
    assert "challenge" in result
    assert result["challenge"]["unverified_count"] >= 1
    assert "«UNVERIFIED:" in result["text"]
    assert any(e.get("type") == "tool" or e.get("kind") == "tool" or "tool" in str(e) for e in events)


def test_workforce_run_emits_worker_and_citation_events() -> None:
    def tool_fn(name, args):
        if name == "vault_search":
            return {
                "ok": True,
                "data": {
                    "hits": [
                        {
                            "file_id": "f1",
                            "filename": "nda.pdf",
                            "locator": "p.1",
                            "quote": "Confidential Information",
                        }
                    ]
                },
            }
        if name == "write_output":
            return {"ok": True, "data": {"id": "o1", "filename": args.get("filename")}}
        if name == "list_files":
            return {"ok": True, "data": {"files": [{"filename": "nda.pdf"}]}}
        return {"ok": True, "data": {}}

    plan = Plan(
        workers=["retriever", "reviewer", "drafter", "challenger"],
        rationale="t",
        steps=[
            PlanStep("retriever", "Review this NDA and draft counsel notes", ["vault_search", "cite"], 0),
            PlanStep("reviewer", "Review this NDA and draft counsel notes", ["vault_search", "list_files"], 0),
            PlanStep("drafter", "Review this NDA and draft counsel notes", ["vault_search", "write_output"], 1),
            PlanStep("challenger", "Review this NDA and draft counsel notes", ["cite"], 2),
        ],
    )
    final, events = run_workforce(
        query="Review this NDA and draft counsel notes",
        run_id="api-p3",
        plan=plan,
        approved=True,
        tool_fn=tool_fn,
        model_fn=None,
    )
    types = {e["type"] for e in events}
    assert "worker_start" in types
    assert "worker_end" in types
    assert "tool_start" in types
    assert "tool_end" in types
    assert "citation" in types
    assert final.get("status") == "completed"
    # Drafter body may lack cites on every sentence; challenger should flag
    assert final.get("challenge") or "«UNVERIFIED:" in str(final.get("final_text") or "")
