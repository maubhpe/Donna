"""T1b: the background worker runs a queued workflow end to end (real jobs module, no patched-in functions).

Guards the 0.5.4 regression where jobs.execute_workflow_steps imported a review
function that no longer existed, so every worker workflow run failed on import.
Only the DB session factory and the column extractor (a recording stub that
delegates to the real local extractor) are swapped; review_tables is real.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "shared-py"))
sys.path.insert(0, str(REPO / "packages" / "harness"))

from donna_api import models as M  # noqa: E402
from donna_api.routers.workflows import _def  # noqa: E402

INSTRUCTIONS = "Which governing law applies?"
CLAUSE = "This agreement is governed by the law of Victoria."


def test_jobs_module_imports_cleanly_and_review_names_resolve() -> None:
    jobs = importlib.import_module("donna_api.jobs")
    rt = importlib.import_module("donna_api.review_tables")
    # Every name execute_workflow_steps imports from review_tables must exist for real.
    for name in ("ReviewSchemaError", "parse_schema", "run_review_table"):
        assert hasattr(rt, name), name
    assert "run_review_stub" not in Path(jobs.__file__).read_text()


@pytest.fixture()
def factory():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # one in-memory DB shared by every session the worker opens
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    M.Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    s = make()
    for row in (
        M.Org(id="org-1", name="Firm"),
        M.User(id="user-1", org_id="org-1", email="l@example.com", display_name="L", password_hash="x"),
        M.Matter(id="matter-1", org_id="org-1", title="Supply deal", owner_id="user-1"),
        M.File(
            id="file-1",
            org_id="org-1",
            matter_id="matter-1",
            filename="supply.txt",
            mime="text/plain",
            content_hash="h",
            object_key="k",
            created_by="user-1",
        ),
        M.Chunk(
            id="chunk-1",
            file_id="file-1",
            matter_id="matter-1",
            ordinal=0,
            locator="p1",
            text=f"The supplier delivers monthly. {CLAUSE} Payment is due in 30 days.",
        ),
    ):
        s.add(row)
        s.commit()
    s.close()
    return make


def _screen_create_body() -> dict:
    """Exactly what workflows-pane.tsx onCreate POSTs (defaultFiveStageGraph)."""
    names = ["ingest", "research", "draft", "review", "produce"]
    nodes = [
        {
            "id": f"n-{k}",
            "type": k,
            "position": {"x": 40 + i * 200, "y": 120},
            "data": {"label": k.capitalize(), "kind": k, "tools": [], "skills": []},
        }
        for i, k in enumerate(names)
    ]
    edges = [
        {"id": f"e-{i + 1}", "source": f"n-{names[i]}", "target": f"n-{names[i + 1]}"} for i in range(4)
    ]
    return {"name": "New workflow", "enabled": True, "steps": [], "graph": {"nodes": nodes, "edges": edges}}


def _screen_patch_body(created_graph: dict) -> dict:
    """What onSave PATCHes after the User types stage instructions on the canvas.

    React Flow nodes come back with its own extras (measured/selected/dragging); data
    carries label/kind/tools/skills/instructions as set by StageBindPanel.
    """
    typed = {
        "n-ingest": "Read every Matter File.",
        "n-research": "Look for the governing law clause.",
        "n-draft": "Draft a one-line note on governing law.",
        "n-review": INSTRUCTIONS,
        "n-produce": "Produce the note as a Matter Output.",
    }
    nodes = []
    for n in created_graph["nodes"]:
        node = dict(n)
        node["measured"] = {"width": 120, "height": 58}
        node["selected"] = node["id"] == "n-review"
        node["dragging"] = False
        node["data"] = {**n["data"], "instructions": typed[n["id"]]}
        nodes.append(node)
    return {"name": "Law check", "enabled": True, "graph": {"nodes": nodes, "edges": created_graph["edges"]}}


class _Actor:
    id = "user-1"
    org_id = "org-1"
    role = "lawyer"


def _save_like_screen(factory) -> str:
    """POST then PATCH through the API route functions with the same pydantic models."""
    from donna_api.routers import workflows as wf

    s = factory()
    try:
        created = wf.create_workflow(wf.WorkflowIn.model_validate(_screen_create_body()), db=s, actor=_Actor())
        wid = created["workflow"]["id"]
        patched = wf.patch_workflow(
            wid,
            wf.WorkflowPatch.model_validate(_screen_patch_body(created["workflow"]["graph"])),
            db=s,
            actor=_Actor(),
        )
        steps = patched["workflow"]["steps"]
        # The saved step for the canvas Review stage is a review-table run, not record-only.
        assert [x["kind"] for x in steps] == ["ingest", "research", "draft", "tabular_review", "produce"]
        assert "schema" not in steps[3]
        return wid
    finally:
        s.close()


@pytest.fixture()
def spies(monkeypatch: pytest.MonkeyPatch):
    """Record every extractor question and every model call (stub model)."""
    rt = importlib.import_module("donna_api.review_tables")
    from donna_api import llm

    asked: list[str] = []
    prompts: list[list[dict]] = []
    real_extract = rt.extract_field

    def stub_extract(text: str, question: str):
        asked.append(question)
        return real_extract(text, question)

    def stub_model(*_a, **kw):
        prompts.append(list(kw.get("messages") or []))
        return "stub"

    monkeypatch.setattr(rt, "extract_field", stub_extract)
    monkeypatch.setattr(llm, "complete_chat", stub_model)
    return asked, prompts


def _assert_stage_results(results: list[dict], asked: list[str], prompts: list[list[dict]]) -> None:
    by_kind = {r["kind"]: r for r in results}
    assert list(by_kind) == ["ingest", "research", "draft", "tabular_review", "produce"]
    review = by_kind["tabular_review"]
    assert review["instructions"] == INSTRUCTIONS
    # The Review question the stage asked of the Matter File is exactly its instructions.
    assert asked == [INSTRUCTIONS]
    assert CLAUSE in json.dumps(review["rows"])
    # No model is configured here: Research / Draft / Produce (model stages since 0.5.5,
    # see test_workflow_stage_run.py) fail plainly instead of inventing output.
    assert prompts == []
    for stage in ("research", "draft", "produce"):
        assert by_kind[stage]["status"] == "failed"
        assert by_kind[stage]["error"].startswith("No model is set up")
    assert by_kind["research"]["instructions"] == "Look for the governing law clause."
    assert by_kind["draft"]["instructions"] == "Draft a one-line note on governing law."
    assert by_kind["produce"]["instructions"] == "Produce the note as a Matter Output."
    assert by_kind["ingest"]["instructions"] == "Read every Matter File."


def test_api_run_of_screen_saved_workflow_asks_review_instructions(
    factory, spies, monkeypatch: pytest.MonkeyPatch
) -> None:
    from donna_api.routers import workflows as wf

    asked, prompts = spies
    wid = _save_like_screen(factory)
    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        out = wf.run_workflow(wid, wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config={})
        _assert_stage_results(out["results"], asked, prompts)
        table_id = next(r["table_id"] for r in out["results"] if r["kind"] == "tabular_review")
        assert json.loads(s.get(M.ReviewTable, table_id).schema_json)[0]["prompt"] == INSTRUCTIONS
    finally:
        s.close()


def test_worker_run_of_screen_saved_workflow_asks_review_instructions(factory, spies, monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = importlib.import_module("donna_api.jobs")
    asked, prompts = spies
    wid = _save_like_screen(factory)
    s = factory()
    s.add(
        M.WorkflowRun(
            id="run-1",
            workflow_id=wid,
            matter_id="matter-1",
            status="queued",
            result_json=json.dumps({"actor_id": "user-1"}),
        )
    )
    s.commit()
    s.close()
    monkeypatch.setattr(jobs, "_session", lambda: factory())

    out = jobs.process_workflow_run("run-1", config={"inference": {"base_url": ""}})

    assert out["ok"] is True, out
    results = out["results"]
    # Worker shape: Review → table rows; model stages fail plainly (no model configured); instructions carried.
    kinds = [r["kind"] for r in results]
    assert kinds == ["ingest", "research", "draft", "tabular_review", "produce"]
    review = results[3]
    assert review["instructions"] == INSTRUCTIONS
    assert asked == [INSTRUCTIONS]
    assert CLAUSE in json.dumps(review["rows"])
    assert prompts == []
    assert [r.get("status") for r in results[1:3]] == ["failed", "failed"]
    assert [r["instructions"] for r in results] == [
        "Read every Matter File.",
        "Look for the governing law clause.",
        "Draft a one-line note on governing law.",
        INSTRUCTIONS,
        "Produce the note as a Matter Output.",
    ]
    s = factory()
    run = s.get(M.WorkflowRun, "run-1")
    assert run.status == "completed"
    table = s.get(M.ReviewTable, review["table_id"])
    assert json.loads(table.schema_json)[0]["prompt"] == INSTRUCTIONS
    assert s.query(M.ReviewRow).filter_by(table_id=table.id).count() >= 1
    s.close()


def test_review_stage_without_instructions_stays_record_only(factory, spies, monkeypatch: pytest.MonkeyPatch) -> None:
    from donna_api.routers import workflows as wf

    asked, _ = spies
    s = factory()
    try:
        created = wf.create_workflow(wf.WorkflowIn.model_validate(_screen_create_body()), db=s, actor=_Actor())
        steps = created["workflow"]["steps"]
        assert steps[3]["kind"] == "review"
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        out = wf.run_workflow(created["workflow"]["id"], wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config={})
        assert [r["kind"] for r in out["results"]][3] == "review"
        assert asked == []
        assert s.query(M.ReviewTable).count() == 0
    finally:
        s.close()


def test_review_step_saved_before_fix_runs_on_instructions(factory, spies, monkeypatch: pytest.MonkeyPatch) -> None:
    """A step stored as kind=review (pre-T1c save) with instructions still runs as a review table."""
    from donna_api.routers import workflows as wf

    asked, _ = spies
    s = factory()
    try:
        definition = json.dumps(
            {"steps": [{"order": 1, "kind": "review", "name": "Review", "instructions": INSTRUCTIONS, "tools": [], "skills": []}]}
        )
        s.add(M.Workflow(id="wf-old", org_id="org-1", name="Old", enabled=True, definition=definition))
        s.commit()
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        out = wf.run_workflow("wf-old", wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config={})
        assert out["results"][0]["kind"] == "tabular_review"
        assert asked == [INSTRUCTIONS]
    finally:
        s.close()
