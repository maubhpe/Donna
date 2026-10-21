"""WORKFLOWS UPLIFT 0.5.4 T1: stage instructions, workflow delete, empty pane, composer chips."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "shared-py"))
sys.path.insert(0, str(REPO / "packages" / "harness"))

from donna_api import jobs  # noqa: E402
from donna_api.deletes import WORKFLOW_CHILD_TABLES, purge_workflow  # noqa: E402
from donna_api.models import Base, Matter, Org, ReviewTable, User, Workflow, WorkflowRun  # noqa: E402
from donna_api.routers import workflows as wf  # noqa: E402
from donna_api.routers.workflows import _def, _out, _steps_from_graph  # noqa: E402

WEB = REPO / "apps" / "web-next"
LA = (WEB / "lib" / "legal-assistant.tsx").read_text()
PANE = (WEB / "lib" / "workflows-pane.tsx").read_text()
CSS = (WEB / "app" / "globals.css").read_text()


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _fk(conn, _):  # Postgres always enforces; make sqlite match
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="NDA", owner_id=user.id)
    for row in (org, user, matter):  # parents first: FKs are enforced
        session.add(row)
        session.commit()
    try:
        yield session
    finally:
        session.close()


def _actor() -> MagicMock:
    actor = MagicMock()
    actor.id = "user-1"
    actor.org_id = "org-1"
    actor.role = "lawyer"
    return actor


def _graph() -> dict:
    return {
        "nodes": [
            {
                "id": "n-research",
                "type": "research",
                "position": {"x": 0, "y": 0},
                "data": {
                    "label": "Find clauses",
                    "kind": "research",
                    "tools": [],
                    "skills": [],
                    "instructions": "  Find every confidentiality clause.  ",
                },
            },
            {
                "id": "n-draft",
                "type": "draft",
                "position": {"x": 200, "y": 0},
                "data": {"label": "Draft", "kind": "draft", "tools": [], "skills": []},
            },
        ],
        "edges": [{"id": "e1", "source": "n-research", "target": "n-draft"}],
    }


# --- stage instructions -------------------------------------------------------


def test_stage_instructions_persist_in_definition(db: Session) -> None:
    raw = _def([], _graph())
    payload = json.loads(raw)
    nodes = {n["id"]: n for n in payload["graph"]["nodes"]}
    assert nodes["n-research"]["data"]["instructions"] == "Find every confidentiality clause."
    assert nodes["n-draft"]["data"]["instructions"] == ""
    w = Workflow(id="wf-i", org_id="org-1", name="I", enabled=True, definition=raw)
    db.add(w)
    db.commit()
    out = _out(db.get(Workflow, "wf-i"))
    research = next(s for s in out["steps"] if s["kind"] == "research")
    assert research["instructions"] == "Find every confidentiality clause."
    assert out["graph"]["nodes"][0]["data"]["instructions"] == "Find every confidentiality clause."


def test_steps_from_graph_carry_instructions_capped() -> None:
    g = _graph()
    g["nodes"][1]["data"]["instructions"] = "x" * (wf.INSTRUCTIONS_MAX + 50)
    steps = _steps_from_graph(g)
    assert steps[0]["instructions"] == "Find every confidentiality clause."
    assert len(steps[1]["instructions"]) == wf.INSTRUCTIONS_MAX


def test_patch_saves_instructions(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wf, "audit", lambda *a, **k: None)
    w = Workflow(id="wf-p", org_id="org-1", name="P", enabled=True, definition=_def([], {"nodes": [], "edges": []}))
    db.add(w)
    db.commit()
    out = wf.patch_workflow("wf-p", wf.WorkflowPatch(graph=wf.WorkflowGraph(**_graph())), db=db, actor=_actor())
    steps = out["workflow"]["steps"]
    assert steps[0]["instructions"] == "Find every confidentiality clause."


def test_run_feeds_stage_instructions(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workflow(id="wf-r", org_id="org-1", name="Run", enabled=True, definition=_def([], _graph()))
    db.add(w)
    db.commit()
    matter = db.get(Matter, "matter-1")
    monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
    monkeypatch.setattr(wf, "audit", lambda *a, **k: None)
    result = wf.run_workflow("wf-r", wf.RunIn(matter_id="matter-1"), db=db, actor=_actor(), config={})
    by_kind = {r["kind"]: r for r in result["results"]}
    assert by_kind["research"]["instructions"] == "Find every confidentiality clause."
    assert by_kind["draft"]["instructions"] == ""
    stored = json.loads(db.query(WorkflowRun).filter_by(workflow_id="wf-r").one().result_json)
    assert stored[0]["instructions"] == "Find every confidentiality clause."


def test_tabular_review_stage_uses_instructions_as_column_prompt(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = [{"order": 1, "kind": "tabular_review", "name": "Risks", "instructions": "List each risk."}]
    w = Workflow(id="wf-t", org_id="org-1", name="T", enabled=True, definition=_def(steps))
    db.add(w)
    db.commit()
    matter = db.get(Matter, "matter-1")
    monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
    monkeypatch.setattr(wf, "audit", lambda *a, **k: None)
    monkeypatch.setattr(wf, "run_review_table", lambda _db, _t: [])
    result = wf.run_workflow("wf-t", wf.RunIn(matter_id="matter-1"), db=db, actor=_actor(), config={})
    row = result["results"][0]
    assert row["instructions"] == "List each risk."
    table = db.get(ReviewTable, row["table_id"])
    assert json.loads(table.schema_json)[0]["prompt"] == "List each risk."


def test_worker_path_feeds_instructions(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    import donna_api.review_tables as rt

    steps = [{"order": 1, "kind": "tabular_review", "name": "Risks", "instructions": "List each risk."}]
    w = Workflow(id="wf-j", org_id="org-1", name="J", enabled=True, definition=_def(steps))
    db.add(w)
    db.commit()
    # T1b: jobs now calls the real run_review_table (no Matter Files here → no rows).
    assert not hasattr(rt, "run_review_stub")
    results = jobs.execute_workflow_steps(db, {}, w, db.get(Matter, "matter-1"), _actor())
    assert results[0]["instructions"] == "List each risk."
    table = db.get(ReviewTable, results[0]["table_id"])
    assert json.loads(table.schema_json)[0]["prompt"] == "List each risk."


# --- delete -----------------------------------------------------------------


def test_every_workflow_fk_table_is_purged() -> None:
    fk_tables = {
        t.name
        for t in Base.metadata.sorted_tables
        for col in t.columns
        for fk in col.foreign_keys
        if fk.column.table.name == "workflows"
    }
    assert fk_tables <= set(WORKFLOW_CHILD_TABLES), fk_tables - set(WORKFLOW_CHILD_TABLES)


def test_delete_workflow_removes_runs_fk_safe(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wf, "audit", lambda *a, **k: None)
    w = Workflow(id="wf-d", org_id="org-1", name="Doomed", enabled=True, definition=_def([], _graph()))
    db.add(w)
    db.flush()
    db.add_all(
        [
            WorkflowRun(workflow_id="wf-d", matter_id="matter-1", status="completed", result_json="[]"),
            WorkflowRun(workflow_id="wf-d", matter_id="matter-1", status="completed", result_json="[]"),
        ]
    )
    db.commit()
    out = wf.delete_workflow("wf-d", db=db, actor=_actor())
    assert out == {"ok": True, "deleted_runs": 2}
    assert db.get(Workflow, "wf-d") is None
    assert db.query(WorkflowRun).count() == 0
    assert db.get(Matter, "matter-1") is not None


def test_delete_workflow_other_org_or_missing_is_404(db: Session) -> None:
    db.add(Org(id="org-2", name="Other"))
    db.commit()
    db.add(Workflow(id="wf-x", org_id="org-2", name="X", enabled=True, definition="{}"))
    db.commit()
    for wid in ("wf-x", "nope"):
        with pytest.raises(HTTPException) as exc:
            wf.delete_workflow(wid, db=db, actor=_actor())
        assert exc.value.status_code == 404
    assert db.get(Workflow, "wf-x") is not None


def test_purge_workflow_returns_zero_without_runs(db: Session) -> None:
    w = Workflow(id="wf-z", org_id="org-1", name="Z", enabled=True, definition="{}")
    db.add(w)
    db.commit()
    assert purge_workflow(db, w) == 0


# --- Workflows screen ---------------------------------------------------------


def test_workflows_screen_single_path_and_empty_pane() -> None:
    assert 'WORKFLOWS_EMPTY_PANE = "Create, Select, or Delete a Workflow"' in PANE
    assert "{WORKFLOWS_EMPTY_PANE}" in PANE
    assert ">Select<" not in PANE
    for gone in ("New Style", "Density", "density", "canvasStyle", "data-style", "data-density"):
        assert gone not in PANE, gone
    for gone in ("data-density", "data-style", ".wf-view-controls", ".wf-bind-head"):
        assert gone not in CSS, gone


def test_workflows_screen_delete_uses_shared_confirm_tile() -> None:
    assert 'import { ConfirmDeleteTile } from "./confirm-delete-tile";' in PANE
    assert "<ConfirmDeleteTile" in PANE
    assert "disabled={!selected || deletePending || confirmDelete}" in PANE
    assert 'method: "DELETE"' in PANE
    assert "<Err text={deleteError} />" in PANE


def test_stage_tile_order_name_instructions_picker() -> None:
    panel = PANE.split("function StageBindPanel", 1)[1].split("function WorkflowCanvasBody", 1)[0]
    assert "wf-bind-head" not in panel
    i_name = panel.index('aria-label="Stage name"')
    i_remove = panel.index("Remove\n        </Button>")
    i_instr = panel.index("Instructions (ad-hoc)")
    i_picker = panel.index('className="wf-bind-cols"')
    assert i_name < i_remove < i_instr < i_picker
    assert "Library" not in panel


# --- Legal Assistant composer -------------------------------------------------


def test_composer_five_chips_in_order() -> None:
    form = LA.split('<form className="chat-composer"', 1)[1]
    chips = form.split('aria-label="Quick actions"', 1)[1].split("chat-composer-box", 1)[0]
    labels = re.findall(r'aria-label="(Prompts|Playbook|Workflow|Use Library|Fill PDF Form)"', chips)
    assert labels == ["Prompts", "Playbook", "Workflow", "Use Library", "Fill PDF Form"]


def test_matter_bar_at_top_of_pane_not_in_composer() -> None:
    """LA-TOPBAR-RESTORE (0.5.7): Matter picker + New chat back in the pane's top matter bar
    (as at 477c1a4, before 0.5.4); the composer starts with the five-chip row."""
    pane = LA.split('    <div className="chat">\n', 1)[1]
    bar = pane.split('<div className="chat-thread"', 1)[0]
    assert bar.lstrip().startswith('<div className="chat-matter-bar">')
    i_matter = bar.index('aria-label="Matter"')
    i_spacer = bar.index('className="chat-matter-bar-spacer"')
    i_new = bar.index('aria-label="New chat"')
    assert i_matter < i_spacer < i_new
    assert 'id="la-matter-vault"' in bar
    assert "onValueChange={(value) => void onMatterChange(value)}" in bar
    assert "onClick={() => newChat()}" in bar
    form = LA.split('<form className="chat-composer"', 1)[1]
    assert 'aria-label="Matter"' not in form and 'aria-label="New chat"' not in form
    assert "chat-composer-top" not in LA and "chat-matter-bar" not in form
    # Chip row is the composer's first row.
    assert form.split(">", 1)[1].lstrip().startswith('<div className="chat-quick chat-quick-inline"')
    css = (WEB / "app" / "globals.css").read_text()
    assert "chat-composer-top" not in css
    assert ".chat-matter-bar {" in css and ".chat-matter-bar-spacer {" in css


def test_workflow_chip_keeps_matter_context() -> None:
    chip = LA.split('aria-label="Workflow"', 1)[0].rsplit("<Select\n", 1)[1]
    assert "!matterId" in chip  # disabled until a matter is open
    run = LA.split("async function runWorkflow(", 1)[1].split("async function onMatterChange(", 1)[0]
    assert "matter_id: matterId" in run and "if (!matterId)" in run


def test_workflow_chip_inserts_prompt_and_runs_only_on_send() -> None:
    assert 'WORKFLOW_EMPTY_LABEL = "No saved workflows yet"' in LA
    pick = LA.split("function onPickWorkflow(", 1)[1].split("async function runWorkflow(", 1)[0]
    assert "setDraft(text)" in pick
    assert "/run" not in pick and "send(" not in pick  # no auto-send
    submit = LA.split("function onSubmit(", 1)[1].split("function applyQuickAction(", 1)[0]
    assert submit.count("armedWorkflowFor(text)") == 2  # button Send + Enter
    run = LA.split("async function runWorkflow(", 1)[1].split("async function onMatterChange(", 1)[0]
    assert "`/workflows/${id}/run`" in run
    chip = LA.split('aria-label="Workflow"', 1)[1].split("</Select>", 1)[0]
    assert 'side="top"' in chip
