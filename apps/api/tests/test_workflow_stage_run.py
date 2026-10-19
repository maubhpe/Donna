"""0.5.5 T1 WORKFLOW STAGE INSTRUCTIONS: Research / Draft / Produce follow their instructions.

Built from a workflow saved exactly the way the Workflows screen saves it
(workflows-pane.tsx create + save payloads through the API request models), then
run on the API path and on the background worker with a stub model that records
every prompt and the tools offered. Only the DB session factory and the model
call are swapped; the sandbox, tool loop, Matter Outputs lane and gates are real.
"""

from __future__ import annotations

import importlib
import json
import re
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
from donna_api import workflow_stages as ws  # noqa: E402

CLAUSE = "This agreement is governed by the law of Victoria."
INSTR = {
    "n-ingest": "Read every Matter File.",
    "n-research": "Find the governing law clause and say which state it names.",
    "n-draft": "Draft a short advice note on governing law for the client.",
    "n-review": "Which governing law applies?",
    "n-produce": "Produce the advice note as a Word file titled Governing law note.",
}
SYSTEM_TOOL_SLUGS = (
    "list_files",
    "read_file",
    "vault_search",
    "grep_files",
    "cite",
    "write_output",
    "produce_office",
    "fill_pdf_form",
)
JARGON = re.compile(
    r"vault|tabular|rag\b|\bpin\b|\bspan\b|bucket|object_key|library_item_id|output_id|file_id|curl|"
    r"/v1/|" + "|".join(sorted(ws.TOOL_LABEL, key=len, reverse=True)),
    re.I,
)


@pytest.fixture()
def factory(tmp_path):
    engine = create_engine(
        "sqlite://", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    M.Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    s = make()
    rows: list = [
        M.Org(id="org-1", name="Firm"),
        M.User(id="user-1", org_id="org-1", email="l@example.com", display_name="L", password_hash="x"),
        M.Matter(id="matter-1", org_id="org-1", title="Supply deal", owner_id="user-1"),
        M.File(
            id="file-1", org_id="org-1", matter_id="matter-1", filename="supply.txt", mime="text/plain",
            content_hash="h", object_key="k", created_by="user-1",
        ),
        M.Chunk(
            id="chunk-1", file_id="file-1", matter_id="matter-1", ordinal=0, locator="p1",
            text=f"The supplier delivers monthly. {CLAUSE} Payment is due in 30 days.",
        ),
        M.LibraryCollection(id="col-1", org_id="org-1", key="precedents", name="Precedents"),
        M.LibraryItem(
            id="lib-1", org_id="org-1", collection_id="col-1", title="Precedent NDA",
            body_text="Governed by the law of New South Wales.", object_key="library/precedents/nda.docx",
        ),
        # Web search skill is Off and its connector disabled: Admin has not turned web on.
        M.Connector(org_id="org-1", kind="web_search", name="Web search", enabled=False,
                    config_json=json.dumps({"endpoint": "http://search.example/q"})),
        M.Skill(id="sk-firm", slug="au_governing_law", name="AU Governing Law", enabled=True, closed=True,
                builtin=False, scope="firm", body="Always quote the governing law clause word for word."),
        M.Skill(id="sk-off", slug="au_old_pack", name="Old Pack", enabled=False, closed=True,
                builtin=False, scope="firm", body="Never used."),
        M.Skill(id="sk-web", slug="web_search", name="web_search", enabled=False, closed=False,
                builtin=True, scope="system"),
    ]
    rows += [
        M.Skill(id=f"sys-{slug}", slug=slug, name=slug, enabled=True, closed=True, builtin=True, scope="system")
        for slug in SYSTEM_TOOL_SLUGS
    ]
    for row in rows:
        s.add(row)
        s.commit()
    s.close()
    make.data_dir = tmp_path  # type: ignore[attr-defined]
    return make


def _config(factory) -> dict:
    return {
        "inference": {"base_url": "http://127.0.0.1:11434/v1", "chat_model": "local"},
        "paths": {"data": str(factory.data_dir)},
    }


# --- saved exactly like the Workflows screen ------------------------------------------


def _screen_create_body() -> dict:
    """workflows-pane.tsx onCreate: defaultFiveStageGraph()."""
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
    edges = [{"id": f"e-{i + 1}", "source": f"n-{names[i]}", "target": f"n-{names[i + 1]}"} for i in range(4)]
    return {"name": "New workflow", "enabled": True, "steps": [], "graph": {"nodes": nodes, "edges": edges}}


def _screen_save_body(created_graph: dict) -> dict:
    """workflows-pane.tsx onSave after typing instructions and picking binds in StageBindPanel."""
    binds = {
        "n-research": {"tools": [], "skills": ["au_governing_law", "au_old_pack"]},
        "n-produce": {"tools": ["fill_pdf_form"], "skills": []},
    }
    nodes = []
    for n in created_graph["nodes"]:
        node = dict(n)
        node["measured"] = {"width": 120, "height": 58}
        node["selected"] = False
        node["dragging"] = False
        node["data"] = {**n["data"], **binds.get(n["id"], {}), "instructions": INSTR[n["id"]]}
        nodes.append(node)
    return {"name": "Governing law", "enabled": True, "graph": {"nodes": nodes, "edges": created_graph["edges"]}}


class _Actor:
    id = "user-1"
    org_id = "org-1"
    role = "lawyer"


def _save_like_screen(factory) -> str:
    from donna_api.routers import workflows as wf

    s = factory()
    try:
        created = wf.create_workflow(wf.WorkflowIn.model_validate(_screen_create_body()), db=s, actor=_Actor())
        wid = created["workflow"]["id"]
        saved = wf.patch_workflow(
            wid, wf.WorkflowPatch.model_validate(_screen_save_body(created["workflow"]["graph"])),
            db=s, actor=_Actor(),
        )
        kinds = [x["kind"] for x in saved["workflow"]["steps"]]
        assert kinds == ["ingest", "research", "draft", "tabular_review", "produce"]
        return wid
    finally:
        s.close()


# --- stub model + network spies ---------------------------------------------------------


class StubModel:
    """Scripted local model: one tool turn, then a prose answer, per stage."""

    def __init__(self):
        self.calls: list[dict] = []

    @staticmethod
    def _stage(messages: list[dict]) -> str:
        system = str(messages[0].get("content") or "")
        m = re.search(r"\((Research|Draft|Produce)\) of the workflow", system)
        return m.group(1).lower() if m else "?"

    def __call__(self, *, messages, tools=None, **_kw):
        stage = self._stage(messages)
        offered = sorted({t["function"]["name"] for t in (tools or [])})
        self.calls.append({"stage": stage, "messages": [dict(m) for m in messages], "tools": offered})
        tool_turn = not any(m.get("role") == "tool" for m in messages)
        if stage == "research":
            if tool_turn:
                return {"content": "", "tool_calls": [
                    {"id": "r1", "name": "vault_search", "arguments": {"query": "governing law"}},
                    {"id": "r2", "name": "web_search", "arguments": {"query": "Victoria governing law"}},
                ]}
            return {"content": f"Used vault_search on supply.txt: “{CLAUSE}” It names Victoria.", "tool_calls": []}
        if stage == "draft":
            if tool_turn:
                return {"content": "", "tool_calls": [{"id": "d1", "name": "write_output", "arguments": {
                    "filename": "governing-law-advice.md",
                    "content": "# Advice\n\nThe agreement is governed by the law of Victoria.",
                }}]}
            return {"content": "Drafted the advice note.", "tool_calls": []}
        if stage == "produce":
            if tool_turn:
                return {"content": "", "tool_calls": [{"id": "p1", "name": "produce_office", "arguments": {
                    "format": "docx", "filename": "governing-law-note.docx",
                    "title": "Governing law note", "content": "Governed by the law of Victoria.",
                }}]}
            return {"content": "Produced the Word file.", "tool_calls": []}
        return {"content": "?", "tool_calls": []}

    def for_stage(self, stage: str) -> list[dict]:
        return [c for c in self.calls if c["stage"] == stage]


@pytest.fixture()
def model(monkeypatch: pytest.MonkeyPatch) -> StubModel:
    from donna_api import llm

    stub = StubModel()
    monkeypatch.setattr(llm, "complete_chat_tools", stub)
    return stub


@pytest.fixture()
def net(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Any outbound web call is recorded and refused (must stay empty)."""
    import httpx

    from donna_api import s3store
    from donna_api.sandbox import Sandbox

    class Calls(list):
        stored: list[str]

    calls = Calls()

    def no_egress(self, *, tool, url, **_kw):
        calls.append(f"{tool} {url}")
        raise AssertionError("network call attempted")

    def no_httpx(*a, **_kw):
        calls.append("httpx")
        raise AssertionError("network call attempted")

    monkeypatch.setattr(Sandbox, "_egress_request", no_egress)
    monkeypatch.setattr(httpx, "get", no_httpx)
    monkeypatch.setattr(httpx, "post", no_httpx)
    monkeypatch.setattr(httpx.Client, "request", no_httpx)

    stored: list[str] = []

    def no_store(_target, _config, key, _data, _mime):
        stored.append(key)
        raise s3store.ObjectStoreError("store down in tests")

    monkeypatch.setattr(s3store, "put_bytes", no_store)
    calls.stored = stored
    return calls


# --- shared assertions ------------------------------------------------------------------


def _assert_stages(factory, model: StubModel, net, results: list[dict], reply: str) -> None:
    kinds = [r["kind"] for r in results]
    assert kinds == ["ingest", "research", "draft", "tabular_review", "produce"]
    by = dict(zip(kinds, results))

    # Each model-backed stage's prompt contains its own instructions.
    for stage, node in (("research", "n-research"), ("draft", "n-draft"), ("produce", "n-produce")):
        calls = model.for_stage(stage)
        assert calls, stage
        first_user = next(m for m in calls[0]["messages"] if m["role"] == "user")["content"]
        assert INSTR[node] in first_user, stage
        assert "added instruction for this stage" in first_user
        assert by[stage]["status"] == "done"
        assert by[stage]["instructions"] == INSTR[node]

    # Later stages see what earlier ones found.
    draft_user = next(m for m in model.for_stage("draft")[0]["messages"] if m["role"] == "user")["content"]
    assert "It names Victoria" in draft_user

    # Bound Skill honoured: its contract is in Research's prompt; the Off skill is refused.
    research_sys = model.for_stage("research")[0]["messages"][0]["content"]
    assert "Always quote the governing law clause word for word." in research_sys
    assert "Never used." not in research_sys
    assert by["research"]["skills_used"] == ["au_governing_law"]
    assert by["research"]["skills_refused"] == ["Old Pack"]

    # Bound Tool honoured: offered to Produce (picked there), not to Draft (not picked).
    assert "fill_pdf_form" in model.for_stage("produce")[0]["tools"]
    assert "fill_pdf_form" in model.for_stage("produce")[0]["messages"][0]["content"]
    assert "fill_pdf_form" not in model.for_stage("draft")[0]["tools"]

    # Research: Matter Files only, web fails closed, no network call attempted.
    research_tools = model.for_stage("research")[0]["tools"]
    assert "web_search" not in research_tools and "fetch_url" not in research_tools
    assert not {"write_output", "produce_office"} & set(research_tools)
    assert "Web access is off" in research_sys
    assert by["research"]["tools_used"] == ["vault_search"]
    assert "web_search" in by["research"]["tools_refused"]
    assert list(net) == []
    assert CLAUSE in json.dumps(model.for_stage("research")[1]["messages"])  # search result reached the model

    # Draft / Produce files land in Matter Outputs; no Library object written.
    assert [o["filename"] for o in by["draft"]["outputs"]] == ["governing-law-advice.md"]
    assert [o["filename"] for o in by["produce"]["outputs"]] == ["governing-law-note.docx"]
    s = factory()
    try:
        outs = s.query(M.Output).filter_by(matter_id="matter-1").all()
        assert sorted(o.filename for o in outs) == ["governing-law-advice.md", "governing-law-note.docx"]
        docx = next(o for o in outs if o.filename.endswith(".docx"))
        assert docx.byte_size > 0
        assert "/outputs/" in docx.object_key and "library" not in docx.object_key
        lib = s.get(M.LibraryItem, "lib-1")
        assert lib.object_key == "library/precedents/nda.docx"
        assert lib.body_text == "Governed by the law of New South Wales."
        assert s.query(M.LibraryItem).count() == 1
    finally:
        s.close()
    assert all(k.startswith("matter-1/outputs/") for k in net.stored)

    # Review unchanged; Ingest record-only.
    assert by["tabular_review"]["instructions"] == INSTR["n-review"]
    assert CLAUSE in json.dumps(by["tabular_review"]["rows"])
    assert "status" not in by["ingest"] or by["ingest"].get("status") != "done"

    # Reply: what each stage did, in User language, no System jargon.
    assert "Saved to Matter Outputs: governing-law-advice.md." in reply
    assert "Saved to Matter Outputs: governing-law-note.docx." in reply
    assert "Web access is off" in reply
    assert "Skill “Old Pack” is turned off" in reply
    assert "4. Review — reviewed 1 Matter File." in reply
    assert "It names Victoria" in reply
    assert not JARGON.search(reply), JARGON.search(reply)


def test_api_run_follows_stage_instructions_and_binds(factory, model, net, monkeypatch) -> None:
    from donna_api.routers import workflows as wf

    wid = _save_like_screen(factory)
    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        out = wf.run_workflow(wid, wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config=_config(factory))
    finally:
        s.close()
    _assert_stages(factory, model, net, out["results"], out["reply"])


def test_worker_run_follows_stage_instructions_and_binds(factory, model, net, monkeypatch) -> None:
    jobs = importlib.import_module("donna_api.jobs")
    wid = _save_like_screen(factory)
    s = factory()
    s.add(M.WorkflowRun(id="run-1", workflow_id=wid, matter_id="matter-1", status="queued",
                        result_json=json.dumps({"actor_id": "user-1"})))
    s.commit()
    s.close()
    monkeypatch.setattr(jobs, "_session", lambda: factory())

    out = jobs.process_workflow_run("run-1", config=_config(factory))

    assert out["ok"] is True, out
    _assert_stages(factory, model, net, out["results"], out["reply"])
    s = factory()
    try:
        run = s.get(M.WorkflowRun, "run-1")
        assert run.status == "completed"
        assert json.loads(run.result_json)[1]["instructions"] == INSTR["n-research"]
    finally:
        s.close()


def test_research_offers_web_only_when_admin_turned_it_on(factory, model, net, monkeypatch) -> None:
    """Admin On (skill + connector + endpoint) is the only way web reaches a Research stage."""
    from donna_api.routers import workflows as wf

    s = factory()
    s.get(M.Skill, "sk-web").enabled = True
    s.query(M.Connector).filter_by(kind="web_search").one().enabled = True
    s.commit()
    s.close()
    from donna_api.sandbox import Sandbox, ToolResult

    def fake_egress(self, *, tool, url, **_kw):  # stands in for the configured endpoint
        net.append(f"{tool} {url}")
        return ToolResult(ok=True, data={"results": []})

    monkeypatch.setattr(Sandbox, "_egress_request", fake_egress)
    wid = _save_like_screen(factory)
    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        out = wf.run_workflow(wid, wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config=_config(factory))
    finally:
        s.close()
    assert "web_search" in model.for_stage("research")[0]["tools"]
    assert "Web access is on" in model.for_stage("research")[0]["messages"][0]["content"]
    # Never offered to Draft / Produce.
    assert "web_search" not in model.for_stage("draft")[0]["tools"]
    # The stub's web request went to the (spied) egress lane only because Admin turned it on.
    assert any(c.startswith("web_search ") for c in net)
    assert out["results"][1]["status"] == "done"


def test_no_model_configured_fails_plainly_on_both_paths(factory, net, monkeypatch) -> None:
    """No model set up → each model stage says so; nothing is invented, nothing saved."""
    from donna_api.routers import workflows as wf

    jobs = importlib.import_module("donna_api.jobs")
    cfg = {"inference": {"base_url": ""}, "paths": {"data": str(factory.data_dir)}}
    wid = _save_like_screen(factory)
    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        api_out = wf.run_workflow(wid, wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(), config=cfg)
        s.add(M.WorkflowRun(id="run-2", workflow_id=wid, matter_id="matter-1", status="queued",
                            result_json=json.dumps({"actor_id": "user-1"})))
        s.commit()
    finally:
        s.close()
    monkeypatch.setattr(jobs, "_session", lambda: factory())
    worker_out = jobs.process_workflow_run("run-2", config=cfg)
    for out in (api_out, worker_out):
        by = {r["kind"]: r for r in out["results"]}
        for stage in ("research", "draft", "produce"):
            assert by[stage]["status"] == "failed"
            assert by[stage]["error"] == ws.NO_MODEL_TEXT
            assert by[stage]["outputs"] == [] and by[stage]["text"] == ""
        assert out["reply"].count("not run. " + ws.NO_MODEL_TEXT) == 3
        assert not JARGON.search(out["reply"])
    s = factory()
    try:
        assert s.query(M.Output).count() == 0
    finally:
        s.close()
    assert list(net) == []


def test_plain_text_scrubs_system_jargon() -> None:
    raw = "Used `vault_search` and fetch_url on the matter vault [library_item_id=abc] file_id=123"
    out = ws.plain_text(raw)
    assert not JARGON.search(out), out
    assert "Matter search" in out and "open a web page" in out and "Matter Files" in out
