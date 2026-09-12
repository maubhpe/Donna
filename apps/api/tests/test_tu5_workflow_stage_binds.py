"""TU5: bind closed tools / skills to the five workflow stages; persist + run."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "shared-py"))
sys.path.insert(0, str(REPO / "packages" / "harness"))

from donna_api.models import Base, Matter, Org, Skill, User, Workflow, WorkflowRun  # noqa: E402
from donna_api.routers import workflows as wf  # noqa: E402
from donna_api.routers.workflows import (  # noqa: E402
    _def,
    _normalize_tool_binds,
    _out,
    _steps_from_graph,
)
from donna_harness.policy import CLOSED_TOOLS  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="NDA", owner_id=user.id)
    skill = Skill(
        id="skill-1",
        slug="au_nda_review",
        name="AU NDA Review",
        enabled=True,
        closed=True,
        builtin=False,
        scope="firm",
        description="Firm skill",
    )
    session.add_all([org, user, matter, skill])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _bound_graph() -> dict:
    return {
        "nodes": [
            {
                "id": "n-ingest",
                "type": "ingest",
                "position": {"x": 0, "y": 0},
                "data": {
                    "label": "Ingest",
                    "kind": "ingest",
                    "tools": ["list_files", "web_search"],  # web_search must drop
                    "skills": [],
                },
            },
            {
                "id": "n-research",
                "type": "research",
                "position": {"x": 200, "y": 0},
                "data": {
                    "label": "Research",
                    "kind": "research",
                    "tools": ["search_vault", "vault_search"],  # alias + canon → one
                    "skills": ["au_nda_review"],
                },
            },
            {
                "id": "n-draft",
                "type": "draft",
                "position": {"x": 400, "y": 0},
                "data": {"label": "Draft", "kind": "draft", "tools": ["produce_office"], "skills": []},
            },
            {
                "id": "n-review",
                "type": "review",
                "position": {"x": 600, "y": 0},
                "data": {"label": "Review", "kind": "review", "tools": ["cite"], "skills": []},
            },
            {
                "id": "n-produce",
                "type": "produce",
                "position": {"x": 800, "y": 0},
                "data": {
                    "label": "Produce",
                    "kind": "produce",
                    "tools": ["write_output"],
                    "skills": ["au_nda_review"],
                },
            },
        ],
        "edges": [
            {"id": "e1", "source": "n-ingest", "target": "n-research"},
            {"id": "e2", "source": "n-research", "target": "n-draft"},
            {"id": "e3", "source": "n-draft", "target": "n-review"},
            {"id": "e4", "source": "n-review", "target": "n-produce"},
        ],
    }


def test_normalize_tool_binds_closed_only() -> None:
    assert _normalize_tool_binds(["vault_search", "web_search", "fill_form", "nope"]) == [
        "vault_search",
        "produce_office",
    ]
    assert set(_normalize_tool_binds(list(CLOSED_TOOLS))) <= CLOSED_TOOLS


def test_steps_from_graph_carry_binds() -> None:
    steps = _steps_from_graph(_bound_graph())
    assert [s["kind"] for s in steps] == ["ingest", "research", "draft", "review", "produce"]
    by_kind = {s["kind"]: s for s in steps}
    assert by_kind["ingest"]["tools"] == ["list_files"]
    assert "web_search" not in by_kind["ingest"]["tools"]
    assert by_kind["research"]["tools"] == ["vault_search"]
    assert by_kind["research"]["skills"] == ["au_nda_review"]
    assert by_kind["produce"]["tools"] == ["write_output"]
    assert by_kind["produce"]["skills"] == ["au_nda_review"]


def test_def_sanitizes_graph_binds(db: Session) -> None:
    raw = _def([], _bound_graph())
    payload = json.loads(raw)
    nodes = {n["id"]: n for n in payload["graph"]["nodes"]}
    assert nodes["n-ingest"]["data"]["tools"] == ["list_files"]
    assert "web_search" not in nodes["n-ingest"]["data"]["tools"]
    assert nodes["n-research"]["data"]["tools"] == ["vault_search"]
    w = Workflow(id="wf-binds", org_id="org-1", name="Bound", enabled=True, definition=raw)
    db.add(w)
    db.commit()
    db.refresh(w)
    out = _out(w)
    research = next(s for s in out["steps"] if s["kind"] == "research")
    assert research["tools"] == ["vault_search"]
    assert research["skills"] == ["au_nda_review"]


def test_run_includes_stage_binds(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workflow(
        id="wf-run",
        org_id="org-1",
        name="Pipeline",
        enabled=True,
        definition=_def([], _bound_graph()),
    )
    db.add(w)
    db.commit()

    actor = MagicMock()
    actor.id = "user-1"
    actor.org_id = "org-1"
    actor.role = "lawyer"

    matter = db.get(Matter, "matter-1")
    monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
    monkeypatch.setattr(wf, "assert_skill_runnable", lambda *a, **k: None)
    monkeypatch.setattr(wf, "audit", lambda *a, **k: None)

    result = wf.run_workflow(
        workflow_id="wf-run",
        body=wf.RunIn(matter_id="matter-1"),
        db=db,
        actor=actor,
        config={},
    )
    assert result["run"]["status"] == "completed"
    results = result["results"]
    assert len(results) == 5
    by_kind = {r["kind"]: r for r in results}
    assert by_kind["ingest"]["tools"] == ["list_files"]
    assert by_kind["research"]["tools"] == ["vault_search"]
    assert by_kind["research"]["skills"] == ["au_nda_review"]
    assert by_kind["research"]["skill_results"][0]["ok"] is True
    assert by_kind["produce"]["tools"] == ["write_output"]
    assert by_kind["produce"]["skills"] == ["au_nda_review"]

    runs = db.query(WorkflowRun).filter(WorkflowRun.workflow_id == "wf-run").all()
    assert len(runs) == 1
    loaded = json.loads(runs[0].result_json)
    assert loaded[1]["skills"] == ["au_nda_review"]
