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


def _graph() -> dict:
    return {
        "nodes": [
            {
                "id": "n-ingest",
                "type": "ingest",
                "position": {"x": 0, "y": 0},
                "data": {"label": "Ingest", "kind": "ingest", "instructions": "Read every Matter File."},
            },
            {
                "id": "n-review",
                "type": "review",
                "position": {"x": 200, "y": 0},
                # schema present → tabular review stage; empty schema list keeps the default column
                "data": {"label": "Law check", "kind": "review", "schema": [], "instructions": INSTRUCTIONS},
            },
        ],
        "edges": [{"id": "e1", "source": "n-ingest", "target": "n-review"}],
    }


def test_worker_runs_queued_workflow_with_stage_instructions(factory, monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = importlib.import_module("donna_api.jobs")
    rt = importlib.import_module("donna_api.review_tables")

    # Steps as saved by the Workflows screen; force the tabular-review kind for the Review stage.
    steps = json.loads(_def([], _graph()))["steps"]
    steps[1]["kind"] = "tabular_review"
    s = factory()
    s.add(M.Workflow(id="wf-1", org_id="org-1", name="Law check", enabled=True, definition=_def(steps)))
    s.commit()
    s.add(
        M.WorkflowRun(
            id="run-1",
            workflow_id="wf-1",
            matter_id="matter-1",
            status="queued",
            result_json=json.dumps({"actor_id": "user-1"}),
        )
    )
    s.commit()
    s.close()

    asked: list[str] = []
    real_extract = rt.extract_field

    def stub_extract(text: str, question: str):
        asked.append(question)
        return real_extract(text, question)

    monkeypatch.setattr(jobs, "_session", lambda: factory())
    monkeypatch.setattr(rt, "extract_field", stub_extract)

    out = jobs.process_workflow_run("run-1", config={"inference": {"base_url": ""}})

    assert out["ok"] is True, out
    results = out["results"]
    assert [r["kind"] for r in results] == ["ingest", "tabular_review"]
    assert results[0]["instructions"] == "Read every Matter File."
    review = results[1]
    assert review["instructions"] == INSTRUCTIONS
    # The instructions are the question the Review stage actually asked of the Matter File.
    assert asked == [INSTRUCTIONS]
    assert review["rows"], review
    assert CLAUSE in json.dumps(review["rows"])

    s = factory()
    run = s.get(M.WorkflowRun, "run-1")
    assert run.status == "completed"
    stored = json.loads(run.result_json)
    assert stored[1]["instructions"] == INSTRUCTIONS
    table = s.get(M.ReviewTable, review["table_id"])
    assert json.loads(table.schema_json)[0]["prompt"] == INSTRUCTIONS
    assert s.query(M.ReviewRow).filter_by(table_id=table.id).count() >= 1
    s.close()
