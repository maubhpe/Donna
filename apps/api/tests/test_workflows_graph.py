"""WF2/WF3: workflow graph persist, topo steps, and matter run."""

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

from donna_api.models import Base, Matter, Org, User, Workflow, WorkflowRun  # noqa: E402
from donna_api.routers.workflows import _def, _out, _steps_from_graph  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="NDA", owner_id=user.id)
    session.add_all([org, user, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _sample_graph() -> dict:
    return {
        "nodes": [
            {
                "id": "n-ingest",
                "type": "ingest",
                "position": {"x": 0, "y": 0},
                "data": {"label": "Ingest", "kind": "ingest"},
            },
            {
                "id": "n-research",
                "type": "research",
                "position": {"x": 200, "y": 0},
                "data": {"label": "Research", "kind": "research"},
            },
            {
                "id": "n-draft",
                "type": "draft",
                "position": {"x": 400, "y": 0},
                "data": {"label": "Draft", "kind": "draft"},
            },
            {
                "id": "n-review",
                "type": "review",
                "position": {"x": 600, "y": 0},
                "data": {"label": "Review", "kind": "review"},
            },
            {
                "id": "n-produce",
                "type": "produce",
                "position": {"x": 800, "y": 0},
                "data": {"label": "Produce", "kind": "produce"},
            },
        ],
        "edges": [
            {"id": "e1", "source": "n-ingest", "target": "n-research"},
            {"id": "e2", "source": "n-research", "target": "n-draft"},
            {"id": "e3", "source": "n-draft", "target": "n-review"},
            {"id": "e4", "source": "n-review", "target": "n-produce"},
        ],
    }


def test_steps_from_graph_topo_order() -> None:
    steps = _steps_from_graph(_sample_graph())
    assert [s["kind"] for s in steps] == ["ingest", "research", "draft", "review", "produce"]
    assert [s["order"] for s in steps] == [1, 2, 3, 4, 5]
    assert steps[0]["node_id"] == "n-ingest"
    assert steps[-1]["name"] == "Produce"


def test_def_persists_graph_and_derives_steps() -> None:
    raw = _def([], _sample_graph())
    payload = json.loads(raw)
    assert "graph" in payload
    assert len(payload["graph"]["nodes"]) == 5
    assert len(payload["graph"]["edges"]) == 4
    assert [s["kind"] for s in payload["steps"]] == [
        "ingest",
        "research",
        "draft",
        "review",
        "produce",
    ]


def test_out_roundtrip_graph(db: Session) -> None:
    w = Workflow(
        id="wf-1",
        org_id="org-1",
        name="Briefing",
        enabled=True,
        definition=_def([], _sample_graph()),
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    out = _out(w)
    assert out["name"] == "Briefing"
    assert out["graph"] is not None
    assert len(out["graph"]["nodes"]) == 5
    assert [s["kind"] for s in out["steps"]] == [
        "ingest",
        "research",
        "draft",
        "review",
        "produce",
    ]


def test_run_records_tile_results(db: Session) -> None:
    """Exercise run path helpers: persist run + stub results for MVP tiles."""
    w = Workflow(
        id="wf-2",
        org_id="org-1",
        name="Pipeline",
        enabled=True,
        definition=_def([], _sample_graph()),
    )
    db.add(w)
    db.commit()

    definition = json.loads(w.definition)
    steps = sorted(definition.get("steps") or [], key=lambda s: int(s.get("order") or 0))
    if not steps:
        steps = _steps_from_graph(definition.get("graph"))
    results = []
    for step in steps:
        kind = str(step.get("kind") or "skill")
        results.append({"kind": kind, "name": step.get("name"), "ok": True})
    run = WorkflowRun(
        workflow_id=w.id,
        matter_id="matter-1",
        status="completed",
        result_json=json.dumps(results),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    assert run.status == "completed"
    loaded = json.loads(run.result_json)
    assert [r["kind"] for r in loaded] == ["ingest", "research", "draft", "review", "produce"]
    assert all(r["ok"] for r in loaded)


def test_steps_from_graph_cycle_falls_back_to_position() -> None:
    graph = {
        "nodes": [
            {"id": "a", "type": "ingest", "position": {"x": 10, "y": 0}, "data": {"kind": "ingest", "label": "A"}},
            {"id": "b", "type": "draft", "position": {"x": 0, "y": 0}, "data": {"kind": "draft", "label": "B"}},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "b"},
            {"id": "e2", "source": "b", "target": "a"},
        ],
    }
    steps = _steps_from_graph(graph)
    # Position order: b (x=0) then a (x=10)
    assert [s["node_id"] for s in steps] == ["b", "a"]
