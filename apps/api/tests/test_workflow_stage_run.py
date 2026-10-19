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
    assert "Couldn't search: web access is off." in reply
    assert "Searched the Matter Files." in reply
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


# =====================================================================================
# 0.5.5 T1b — gaps against Done-when 1 (Documenter): Workflows screen Run reply, worker
# Use Library, no-tool-call replies, Research read-only, partway failures.
# All built from the workflow the Workflows screen saves (_save_like_screen).
# =====================================================================================

WEB = REPO / "apps" / "web-next"
LIB_TEXT = "Governed by the law of New South Wales."


def _approve_library(factory) -> None:
    """A Library item is searchable only once a human approved it onto the shelf."""
    s = factory()
    try:
        s.get(M.LibraryItem, "lib-1").approved_by = "user-1"
        s.commit()
    finally:
        s.close()


def _api_run(factory, monkeypatch, wid: str, **body) -> dict:
    from donna_api.routers import workflows as wf

    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
        return wf.run_workflow(
            wid, wf.RunIn(matter_id="matter-1", **body), db=s, actor=_Actor(), config=_config(factory)
        )
    finally:
        s.close()


def _worker_run(factory, monkeypatch, wid: str, run_id: str, payload: dict | None = None) -> dict:
    jobs = importlib.import_module("donna_api.jobs")
    s = factory()
    s.add(M.WorkflowRun(id=run_id, workflow_id=wid, matter_id="matter-1", status="queued",
                        result_json=json.dumps(payload or {"actor_id": "user-1"})))
    s.commit()
    s.close()
    monkeypatch.setattr(jobs, "_session", lambda: factory())
    return jobs.process_workflow_run(run_id, config=_config(factory))


def _line(reply: str, n: int) -> str:
    return next(x for x in reply.splitlines() if x.startswith(f"{n}. "))


def _patch_binds(factory, wid: str, binds: dict[str, dict]) -> None:
    """Re-save from the screen with extra Tool / Skill picks on some stages."""
    from donna_api.routers import workflows as wf

    s = factory()
    try:
        graph = wf.get_workflow(wid, db=s, actor=_Actor())["workflow"]["graph"]
        for n in graph["nodes"]:
            n["data"] = {**n["data"], **binds.get(n["id"], {})}
        wf.patch_workflow(wid, wf.WorkflowPatch.model_validate({"graph": graph}), db=s, actor=_Actor())
    finally:
        s.close()


# --- 1. Workflows screen Run shows the same reply + chips as the Workflow chip ------------


def _node_eval(script: str) -> dict:
    """Transpile lib/workflow-run.ts + lib/artifacts.ts (TypeScript in web-next) and run them."""
    import shutil
    import subprocess
    import tempfile

    node = shutil.which("node")
    ts = WEB / "node_modules" / "typescript"
    if not node or not ts.exists():
        pytest.skip("node / typescript not installed for web-next")
    with tempfile.TemporaryDirectory() as tmp:
        build = (
            "const ts=require(process.argv[1]);const fs=require('fs');const p=require('path');"
            "for (const f of ['workflow-run','artifacts']){"
            "const src=fs.readFileSync(p.join(process.argv[2],'lib',f+'.ts'),'utf8');"
            "const out=ts.transpileModule(src,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}});"
            "fs.writeFileSync(p.join(process.argv[3],f+'.js'),out.outputText);}"
        )
        subprocess.run([node, "-e", build, str(ts), str(WEB), tmp], check=True, capture_output=True)
        out = subprocess.run(
            [node, "-e", script], cwd=tmp, check=True, capture_output=True, text=True
        ).stdout
    return json.loads(out)


def _ui_message(resp: dict, name: str) -> dict:
    payload = json.dumps(resp, default=str)
    script = (
        "const {workflowRunMessage}=require('./workflow-run.js');"
        f"const r={payload};"
        f"process.stdout.write(JSON.stringify(workflowRunMessage(r,{json.dumps(name)})));"
    )
    return _node_eval(script)


def test_screen_run_and_chip_show_same_plain_reply_and_chips(factory, model, net, monkeypatch) -> None:
    """Item 1: both Run surfaces render the server reply + Matter Output chips; no run id."""
    wid = _save_like_screen(factory)
    out = _api_run(factory, monkeypatch, wid)
    msg = _ui_message(out, "Governing law")
    assert msg["content"] == out["reply"]
    assert out["run"]["id"] not in msg["content"]
    assert "Run completed" not in msg["content"] and "results" not in msg["content"]
    assert not JARGON.search(msg["content"])
    assert [a["filename"] for a in msg["artifacts"]] == ["governing-law-advice.md", "governing-law-note.docx"]
    assert all(a["download_url"].endswith("/download") for a in msg["artifacts"])
    # Fallback (no server reply) still uses stage names, never kind ids or the run id.
    fallback = _ui_message({"run": out["run"], "results": [{"kind": "tabular_review"}]}, "Governing law")
    assert "tabular" not in fallback["content"] and out["run"]["id"] not in fallback["content"]
    assert "1. Review — done" in fallback["content"]


def test_screen_and_chip_share_one_run_renderer_source() -> None:
    """Item 1 (source check): Workflows screen Run uses the chip's renderer; no Library picker."""
    pane = (WEB / "lib" / "workflows-pane.tsx").read_text()
    chip = (WEB / "lib" / "legal-assistant.tsx").read_text()
    for src in (pane, chip):
        assert 'from "./workflow-run"' in src and "workflowRunMessage(r," in src
        assert 'from "./download-chips"' in src and "<DownloadChips artifacts=" in src
        assert "<AssistantMarkdown content=" in src
    # Old note with the internal run id + result count is gone.
    assert "r.run.id" not in pane and "r.run?.id ?" not in pane
    assert "result${n" not in pane and "Run ${status}" not in pane
    # No new Library picker on the Workflows screen; it runs on Matter Files only.
    assert "library-picker" not in pane and "LibraryChecklist" not in pane and "library_keys" not in pane
    run_block = pane[pane.index("async function onRun()"):pane.index("return (", pane.index("async function onRun()"))]
    assert "JSON.stringify({ matter_id: matterId })" in run_block


# --- 2. Worker carries Use Library choices ------------------------------------------------


def test_background_run_carries_use_library_into_research(factory, model, net, monkeypatch) -> None:
    """Item 2: run queued with library_keys → worker Research reads that Library too."""
    jobs = importlib.import_module("donna_api.jobs")
    _approve_library(factory)
    wid = _save_like_screen(factory)
    monkeypatch.setattr(jobs, "enqueue_workflow_run", lambda _rid: False)  # no Redis: DB drain
    queued = _api_run(factory, monkeypatch, wid, library_keys=["precedents"], background=True)
    assert queued["run"]["status"] == "queued" and queued["results"] == []
    assert queued["run"]["id"] not in queued["reply"] and not JARGON.search(queued["reply"])
    assert model.calls == []  # nothing ran in the request

    s = factory()
    try:
        row = s.get(M.WorkflowRun, queued["run"]["id"])
        assert json.loads(row.result_json) == {"actor_id": "user-1", "library_keys": ["precedents"]}
    finally:
        s.close()
    monkeypatch.setattr(jobs, "_session", lambda: factory())
    out = jobs.process_workflow_run(queued["run"]["id"], config=_config(factory))
    assert out["ok"] is True, out

    research = model.for_stage("research")
    system = research[0]["messages"][0]["content"]
    assert "Precedents" in system or "precedents" in system  # chosen Library named in the prompt
    tool_msgs = json.dumps([m for m in research[1]["messages"] if m.get("role") == "tool"])
    assert LIB_TEXT in tool_msgs  # Library text reached Research ...
    assert CLAUSE in tool_msgs  # ... as well as the Matter File
    by = {r["kind"]: r for r in out["results"]}
    assert by["research"]["library_keys"] == ["precedents"]
    assert by["research"]["status"] == "done"
    # Library bytes untouched.
    s = factory()
    try:
        assert s.get(M.LibraryItem, "lib-1").body_text == LIB_TEXT
    finally:
        s.close()


def test_background_run_without_library_reads_matter_files_only(factory, model, net, monkeypatch) -> None:
    _approve_library(factory)
    wid = _save_like_screen(factory)
    out = _worker_run(factory, monkeypatch, wid, "run-nolib")
    assert out["ok"] is True, out
    tool_msgs = json.dumps([m for m in model.for_stage("research")[1]["messages"] if m.get("role") == "tool"])
    assert CLAUSE in tool_msgs and LIB_TEXT not in tool_msgs


# --- 3. No tool calls: plain why / what -------------------------------------------------


class TextOnlyModel(StubModel):
    """The local model answers every stage in prose and never calls a tool."""

    def __init__(self, text: dict[str, str]):
        super().__init__()
        self.text = text

    def __call__(self, *, messages, tools=None, **_kw):
        stage = self._stage(messages)
        self.calls.append({"stage": stage, "messages": list(messages), "tools": []})
        return {"content": self.text.get(stage, ""), "tool_calls": []}


@pytest.mark.parametrize("path", ["api", "worker"])
def test_no_tool_calls_say_why_no_file_and_what_research_did(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    stub = TextOnlyModel({"research": "The clause names Victoria.", "draft": "Here is a short note.", "produce": ""})
    monkeypatch.setattr(llm, "complete_chat_tools", stub)
    wid = _save_like_screen(factory)
    out = _api_run(factory, monkeypatch, wid) if path == "api" else _worker_run(factory, monkeypatch, wid, "run-t")
    reply = out["reply"]
    assert _line(reply, 2) == (
        "2. Research — done. It answered without searching the Matter Files: The clause names Victoria. "
        "Skill “Old Pack” is turned off, so it was not used."
    )
    assert ws.NO_FILE_TEXT["no_tools"] in _line(reply, 3)
    assert "Here is a short note." in _line(reply, 3)
    assert _line(reply, 5) == "5. Produce — done. " + ws.NO_FILE_TEXT["no_tools"]
    by = {r["kind"]: r for r in out["results"]}
    assert by["draft"]["no_file_reason"] == "no_tools" and by["draft"]["tool_calls"] == 0
    assert not JARGON.search(reply)
    s = factory()
    try:
        assert s.query(M.Output).count() == 0
    finally:
        s.close()


def test_research_with_no_tools_and_no_text_says_it_found_nothing(factory, net, monkeypatch) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools", TextOnlyModel({}))
    wid = _save_like_screen(factory)
    reply = _api_run(factory, monkeypatch, wid, library_keys=["precedents"])["reply"]
    assert _line(reply, 2).startswith(
        "2. Research — done. It didn't search the Matter Files or the chosen Libraries, and found nothing to report."
    )


def test_research_searched_but_no_text_says_found_nothing(factory, net, monkeypatch) -> None:
    from donna_api import llm

    class SearchSilent(StubModel):
        def __call__(self, *, messages, tools=None, **kw):
            if self._stage(messages) == "research":
                self.calls.append({"stage": "research", "messages": list(messages), "tools": []})
                if not any(m.get("role") == "tool" for m in messages):
                    return {"content": "", "tool_calls": [{"id": "r1", "name": "vault_search",
                                                           "arguments": {"query": "zebra"}}]}
                return {"content": "", "tool_calls": []}
            return super().__call__(messages=messages, tools=tools, **kw)

    monkeypatch.setattr(llm, "complete_chat_tools", SearchSilent())
    wid = _save_like_screen(factory)
    reply = _api_run(factory, monkeypatch, wid)["reply"]
    assert _line(reply, 2).startswith("2. Research — done. Searched the Matter Files. It found nothing to report.")


def test_draft_tools_but_no_save_says_model_did_not_try(factory, net, monkeypatch) -> None:
    from donna_api import llm

    class ReadOnlyDraft(StubModel):
        def __call__(self, *, messages, tools=None, **kw):
            if self._stage(messages) == "draft":
                self.calls.append({"stage": "draft", "messages": list(messages), "tools": []})
                if not any(m.get("role") == "tool" for m in messages):
                    return {"content": "", "tool_calls": [{"id": "d1", "name": "list_files", "arguments": {}}]}
                return {"content": "I read the files.", "tool_calls": []}
            return super().__call__(messages=messages, tools=tools, **kw)

    monkeypatch.setattr(llm, "complete_chat_tools", ReadOnlyDraft())
    wid = _save_like_screen(factory)
    reply = _api_run(factory, monkeypatch, wid)["reply"]
    assert ws.NO_FILE_TEXT["not_tried"] in _line(reply, 3)


# --- 4. Research stays read-only even with a write tool picked ---------------------------


class ResearchTriesToWrite(StubModel):
    def __call__(self, *, messages, tools=None, **kw):
        if self._stage(messages) == "research":
            offered = sorted({t["function"]["name"] for t in (tools or [])})
            self.calls.append({"stage": "research", "messages": [dict(m) for m in messages], "tools": offered})
            if not any(m.get("role") == "tool" for m in messages):
                return {"content": "", "tool_calls": [
                    {"id": "r1", "name": "vault_search", "arguments": {"query": "governing law"}},
                    {"id": "r2", "name": "write_output", "arguments": {"filename": "research.md", "content": "x"}},
                    {"id": "r3", "name": "produce_office", "arguments": {
                        "format": "docx", "filename": "research.docx", "title": "R", "content": "x"}},
                ]}
            return {"content": f"Found: “{CLAUSE}”", "tool_calls": []}
        return super().__call__(messages=messages, tools=tools, **kw)


@pytest.mark.parametrize("path", ["api", "worker"])
def test_research_stays_read_only_with_write_tool_picked(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    stub = ResearchTriesToWrite()
    monkeypatch.setattr(llm, "complete_chat_tools", stub)
    wid = _save_like_screen(factory)
    _patch_binds(factory, wid, {"n-research": {"tools": ["write_output", "produce_office", "fill_pdf_form"]}})
    out = _api_run(factory, monkeypatch, wid) if path == "api" else _worker_run(factory, monkeypatch, wid, "run-ro")

    offered = stub.for_stage("research")[0]["tools"]
    assert not ws.OUTPUT_TOOLS & set(offered), offered
    system = stub.for_stage("research")[0]["messages"][0]["content"]
    assert "Tools picked for this stage" not in system  # write picks not advertised
    by = {r["kind"]: r for r in out["results"]}
    assert by["research"]["outputs"] == []
    assert {"write_output", "produce_office"} <= set(by["research"]["tools_refused"])
    assert ws.READ_ONLY_TEXT in _line(out["reply"], 2)
    # Only Draft and Produce saved Matter Outputs.
    s = factory()
    try:
        names = sorted(o.filename for o in s.query(M.Output).filter_by(matter_id="matter-1"))
    finally:
        s.close()
    assert names == ["governing-law-advice.md", "governing-law-note.docx"]
    assert not JARGON.search(out["reply"])


def test_research_write_call_refused_even_if_gate_lets_it_through(factory, monkeypatch) -> None:
    """Belt and braces: the stage's own tool wrapper refuses writes on Research."""
    from donna_api import llm
    from donna_harness import loop as hl

    stub = ResearchTriesToWrite()
    monkeypatch.setattr(llm, "complete_chat_tools", stub)
    monkeypatch.setattr(hl, "assert_tool_name", lambda name, _slugs: hl.canonical_tool(name))
    s = factory()
    try:
        matter = s.get(M.Matter, "matter-1")
        row = ws.run_model_stage(
            s, _config(factory), matter=matter, org_id="org-1", actor=_Actor(), actor_id="user-1",
            workflow_name="W", step={"kind": "research", "name": "Research"},
            tools=["write_output"], skills=[], instructions="Find it.", notes=[],
        )
        assert row["outputs"] == [] and row["read_only_refused"] is True
        assert s.query(M.Output).count() == 0
        tool_msgs = json.dumps([m for m in stub.for_stage("research")[1]["messages"] if m.get("role") == "tool"])
        assert "Research only reads" in tool_msgs
    finally:
        s.close()


# --- 5. Partway failure lists files already saved ---------------------------------------


class DraftDiesAfterSaving(StubModel):
    def __call__(self, *, messages, tools=None, **kw):
        if self._stage(messages) == "draft" and any(m.get("role") == "tool" for m in messages):
            self.calls.append({"stage": "draft", "messages": list(messages), "tools": []})
            raise RuntimeError("connection reset by local model")
        return super().__call__(messages=messages, tools=tools, **kw)


@pytest.mark.parametrize("path", ["api", "worker"])
def test_stage_that_fails_partway_lists_files_it_saved(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools", DraftDiesAfterSaving())
    wid = _save_like_screen(factory)
    out = _api_run(factory, monkeypatch, wid) if path == "api" else _worker_run(factory, monkeypatch, wid, "run-pw")
    by = {r["kind"]: r for r in out["results"]}
    assert by["draft"]["status"] == "failed" and by["draft"]["error"] == ws.PARTWAY_TEXT
    assert [o["filename"] for o in by["draft"]["outputs"]] == ["governing-law-advice.md"]
    assert _line(out["reply"], 3) == (
        f"3. Draft — stopped partway. {ws.PARTWAY_TEXT} "
        "Saved to Matter Outputs before it stopped: governing-law-advice.md."
    )
    assert "connection reset" not in out["reply"] and not JARGON.search(out["reply"])
    # The saved file is a real Matter Output after the run, and later stages heard about it.
    s = factory()
    try:
        assert s.query(M.Output).filter_by(filename="governing-law-advice.md").count() == 1
    finally:
        s.close()
    assert by["produce"]["status"] == "done"
    if path == "api":
        msg = _ui_message(out, "Governing law")
        assert "governing-law-advice.md" in [a["filename"] for a in msg["artifacts"]]


def test_model_down_before_any_tool_is_not_run_not_partway(factory, net, monkeypatch) -> None:
    from donna_api import llm

    def down(**_kw):
        raise RuntimeError("down")

    monkeypatch.setattr(llm, "complete_chat_tools", down)
    wid = _save_like_screen(factory)
    reply = _api_run(factory, monkeypatch, wid)["reply"]
    assert _line(reply, 3) == f"3. Draft — not run. {ws.MODEL_FAILED_TEXT}"


# =====================================================================================
# 0.5.6 WORKFLOW REPLY WORDING — the reply says only what actually happened.
# =====================================================================================


class ResearchScript(StubModel):
    """Research makes exactly the scripted tool calls, then answers `text`; other stages as StubModel."""

    def __init__(self, calls: list[dict], text: str = ""):
        super().__init__()
        self.script = calls
        self.text = text

    def __call__(self, *, messages, tools=None, **kw):
        if self._stage(messages) == "research":
            offered = sorted({t["function"]["name"] for t in (tools or [])})
            self.calls.append({"stage": "research", "messages": [dict(m) for m in messages], "tools": offered})
            if not any(m.get("role") == "tool" for m in messages):
                return {"content": "", "tool_calls": [
                    {"id": f"s{i}", "name": c["name"], "arguments": c.get("arguments") or {}}
                    for i, c in enumerate(self.script)
                ]}
            return {"content": self.text, "tool_calls": []}
        return super().__call__(messages=messages, tools=tools, **kw)


def _add_matter_files(factory, n: int) -> None:
    s = factory()
    try:
        for i in range(n):
            s.add(M.File(id=f"file-x{i}", org_id="org-1", matter_id="matter-1", filename=f"extra-{i}.txt",
                         mime="text/plain", content_hash=f"h{i}", object_key=f"k{i}", created_by="user-1"))
        s.commit()
    finally:
        s.close()


@pytest.mark.parametrize("path", ["api", "worker"])
def test_research_only_listed_files_says_so(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    _add_matter_files(factory, 3)  # 4 Matter Files in all
    monkeypatch.setattr(llm, "complete_chat_tools", ResearchScript([{"name": "list_files"}], "There are four files."))
    wid = _save_like_screen(factory)
    out = _api_run(factory, monkeypatch, wid) if path == "api" else _worker_run(factory, monkeypatch, wid, "run-ls")
    line = _line(out["reply"], 2)
    assert line.startswith("2. Research — done. Listed 4 Matter Files but didn't search them. There are four files.")
    assert "Searched" not in line and "searched the" not in line.lower().replace("didn't search them", "")
    assert not JARGON.search(out["reply"])
    # Listing only is not what Research was asked to do: the heading says so (stored status unchanged).
    assert out["reply"].startswith("Workflow **Governing law** finished with problems.\n")


def test_research_search_that_did_not_work_is_not_called_searched(factory, net, monkeypatch) -> None:
    from donna_api import llm
    from donna_api.sandbox import Sandbox, ToolResult

    monkeypatch.setattr(Sandbox, "vault_search", lambda self, **_kw: ToolResult(ok=False, error="index unavailable"))
    monkeypatch.setattr(llm, "complete_chat_tools",
                        ResearchScript([{"name": "vault_search", "arguments": {"query": "governing law"}}]))
    wid = _save_like_screen(factory)
    line = _line(_api_run(factory, monkeypatch, wid)["reply"], 2)
    assert "Searched" not in line
    assert "It didn't search the Matter Files, and found nothing to report." in line
    assert "Couldn't search the Matter Files: it did not work." in line
    assert "index unavailable" not in line


def test_research_refused_web_call_says_web_is_off(factory, net, monkeypatch) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools",
                        ResearchScript([{"name": "web_search", "arguments": {"query": "Victoria law"}}], "Nothing new."))
    wid = _save_like_screen(factory)
    line = _line(_api_run(factory, monkeypatch, wid)["reply"], 2)
    assert line.startswith("2. Research — done. It answered without searching the Matter Files: Nothing new.")
    assert "Couldn't search: web access is off." in line
    assert "Searched" not in line
    assert list(net) == []


def test_research_turned_off_search_says_turned_off(factory, net, monkeypatch) -> None:
    from donna_api import llm

    s = factory()
    s.get(M.Skill, "sys-vault_search").enabled = False  # Admin turned Matter search off
    s.get(M.Skill, "sys-grep_files").enabled = False
    s.commit()
    s.close()
    stub = ResearchScript([{"name": "vault_search", "arguments": {"query": "law"}},
                           {"name": "read_file", "arguments": {"file_id": "file-1"}}], "The clause names Victoria.")
    monkeypatch.setattr(llm, "complete_chat_tools", stub)
    wid = _save_like_screen(factory)
    line = _line(_api_run(factory, monkeypatch, wid)["reply"], 2)
    assert "vault_search" not in stub.for_stage("research")[0]["tools"]
    # The read worked, the search was refused: say exactly that.
    assert line.startswith("2. Research — done. Read the Matter Files. The clause names Victoria.")
    assert "Couldn't search the Matter Files: it is turned off for this stage." in line
    assert "Searched" not in line


def test_research_search_that_worked_names_libraries(factory, model, net, monkeypatch) -> None:
    _approve_library(factory)
    wid = _save_like_screen(factory)
    reply = _api_run(factory, monkeypatch, wid, library_keys=["precedents"])["reply"]
    assert _line(reply, 2).startswith("2. Research — done. Searched the Matter Files and the chosen Libraries.")


# --- heading: "completed" only when every stage succeeded ---------------------------------


class CleanModel(StubModel):
    """Every stage does what was asked: Research searches (no web call), Draft/Produce save."""

    def __call__(self, *, messages, tools=None, **kw):
        if self._stage(messages) == "research":
            offered = sorted({t["function"]["name"] for t in (tools or [])})
            self.calls.append({"stage": "research", "messages": [dict(m) for m in messages], "tools": offered})
            if not any(m.get("role") == "tool" for m in messages):
                return {"content": "", "tool_calls": [
                    {"id": "r1", "name": "vault_search", "arguments": {"query": "governing law"}}]}
            return {"content": f"“{CLAUSE}” It names Victoria.", "tool_calls": []}
        return super().__call__(messages=messages, tools=tools, **kw)


def _save_clean(factory) -> str:
    """Screen-saved workflow whose picks are all on (Old Pack pick removed)."""
    wid = _save_like_screen(factory)
    _patch_binds(factory, wid, {"n-research": {"skills": ["au_governing_law"]}})
    return wid


def _run(factory, monkeypatch, path: str, wid: str, run_id: str) -> tuple[dict, bool]:
    if path == "api":
        out = _api_run(factory, monkeypatch, wid)
        return out, out["run"]["problems"]
    out = _worker_run(factory, monkeypatch, wid, run_id)
    assert out["ok"] is True, out
    return out, out["problems"]


@pytest.mark.parametrize("path", ["api", "worker"])
def test_heading_completed_only_when_every_stage_succeeded(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools", CleanModel())
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-ok")
    assert out["reply"].startswith("Workflow **Governing law** completed.\n"), out["reply"]
    assert problems is False
    assert all(r["problem"] is False for r in out["results"])
    assert "Couldn't" not in out["reply"] and "No file was saved" not in out["reply"]
    assert "turned off" not in out["reply"]


@pytest.mark.parametrize("path", ["api", "worker"])
@pytest.mark.parametrize("case", ["no_model", "partway"])
def test_heading_finished_with_problems_when_a_stage_failed(factory, net, monkeypatch, path, case) -> None:
    from donna_api import llm

    if case == "partway":
        monkeypatch.setattr(llm, "complete_chat_tools", DraftDiesAfterSaving())
        cfg = None
    else:
        cfg = {"inference": {"base_url": ""}, "paths": {"data": str(factory.data_dir)}}
    wid = _save_like_screen(factory)
    if path == "api":
        from donna_api.routers import workflows as wf

        s = factory()
        try:
            matter = s.get(M.Matter, "matter-1")
            monkeypatch.setattr(wf, "_get_matter", lambda _db, _actor, _mid: matter)
            out = wf.run_workflow(wid, wf.RunIn(matter_id="matter-1"), db=s, actor=_Actor(),
                                  config=cfg or _config(factory))
        finally:
            s.close()
        problems = out["run"]["problems"]
    else:
        jobs = importlib.import_module("donna_api.jobs")
        s = factory()
        s.add(M.WorkflowRun(id="run-p", workflow_id=wid, matter_id="matter-1", status="queued",
                            result_json=json.dumps({"actor_id": "user-1"})))
        s.commit()
        s.close()
        monkeypatch.setattr(jobs, "_session", lambda: factory())
        out = jobs.process_workflow_run("run-p", config=cfg or _config(factory))
        problems = out["problems"]
    assert out["reply"].startswith("Workflow **Governing law** finished with problems.\n")
    assert "completed" not in out["reply"].splitlines()[0]
    assert problems is True
    # Both Run surfaces show the server reply as-is.
    assert _ui_message(out | {"run": out.get("run") or {}}, "Governing law")["content"] == out["reply"]


def test_web_helper_heading_and_fallback_follow_stage_results() -> None:
    """workflow-run.ts (chip + Workflows screen): heading and fallback text, no server reply."""
    ok = {"run": {"status": "completed"}, "results": [
        {"kind": "research", "name": "Research", "status": "done"},
        {"kind": "tabular_review", "name": "Review", "rows": []},
    ]}
    msg = _ui_message(ok, "W")
    assert msg["content"].startswith("Workflow **W** completed.")
    assert "1. Research — done" in msg["content"] and "2. Review — done" in msg["content"]

    bad = {"run": {"status": "completed"}, "results": [
        {"kind": "research", "name": "Research", "status": "done"},
        {"kind": "draft", "name": "Draft", "status": "failed", "error": "x"},
        {"kind": "skill", "slug": "s", "denied": "off"},
    ]}
    msg = _ui_message(bad, "W")
    assert msg["content"].startswith("Workflow **W** finished with problems.")
    assert "completed" not in msg["content"]
    assert "2. Draft — didn't finish" in msg["content"] and "3. Skill — didn't finish" in msg["content"]

    flagged = {"run": {"status": "completed", "problems": True}, "results": []}
    assert _ui_message(flagged, "W")["content"].startswith("Workflow **W** finished with problems.")
    review_err = {"results": [{"kind": "tabular_review", "error": "bad schema"}]}
    assert "finished with problems" in _ui_message(review_err, "W")["content"]



# --- 0.5.6 fix: problems inside a finished stage flip the heading too ------------------


def _assert_problem(out: dict, problems: bool, line_no: int, text: str) -> None:
    assert out["reply"].startswith("Workflow **Governing law** finished with problems.\n"), out["reply"]
    assert problems is True
    assert text in _line(out["reply"], line_no), _line(out["reply"], line_no)
    assert out["results"][line_no - 1]["problem"] is True
    # The web helper shows the same heading, with the reply and in its fallback.
    assert _ui_message(out, "Governing law")["content"] == out["reply"]
    fallback = _ui_message({"results": out["results"]}, "Governing law")["content"]
    assert fallback.startswith("Workflow **Governing law** finished with problems.")
    assert not JARGON.search(out["reply"])


@pytest.mark.parametrize("path", ["api", "worker"])
def test_refused_skill_on_research_flips_heading(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools", CleanModel())
    wid = _save_like_screen(factory)  # Research picks AU Governing Law + Old Pack (Off)
    out, problems = _run(factory, monkeypatch, path, wid, "run-sk")
    _assert_problem(out, problems, 2, "Skill “Old Pack” is turned off, so it was not used.")
    assert "Couldn't" not in out["reply"]  # the skill is the only problem


@pytest.mark.parametrize("path", ["api", "worker"])
def test_refused_skill_on_record_only_stage_flips_heading(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools", CleanModel())
    wid = _save_clean(factory)
    _patch_binds(factory, wid, {"n-ingest": {"skills": ["au_old_pack"]}})
    out, problems = _run(factory, monkeypatch, path, wid, "run-ing")
    _assert_problem(out, problems, 1, "1. Ingest — recorded. Skill “Old Pack” is turned off, so it was not used.")


@pytest.mark.parametrize("path", ["api", "worker"])
def test_couldnt_line_flips_heading(factory, net, monkeypatch, path) -> None:
    from donna_api import llm
    from donna_api.sandbox import Sandbox, ToolResult

    monkeypatch.setattr(Sandbox, "vault_search", lambda self, **_kw: ToolResult(ok=False, error="down"))
    monkeypatch.setattr(llm, "complete_chat_tools", CleanModel())
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-cn")
    _assert_problem(out, problems, 2, "Couldn't search the Matter Files: it did not work.")


@pytest.mark.parametrize("path", ["api", "worker"])
def test_web_off_line_flips_heading(factory, model, net, monkeypatch, path) -> None:
    """Research asked for the web and was refused: "Couldn't search: web access is off."."""
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-web")
    _assert_problem(out, problems, 2, ws.WEB_OFF_TEXT)
    assert list(net) == []


@pytest.mark.parametrize("path", ["api", "worker"])
def test_no_file_line_flips_heading(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    class DraftTextOnly(CleanModel):
        def __call__(self, *, messages, tools=None, **kw):
            if self._stage(messages) == "draft":
                self.calls.append({"stage": "draft", "messages": list(messages), "tools": []})
                return {"content": "Here is a note.", "tool_calls": []}
            return super().__call__(messages=messages, tools=tools, **kw)

    monkeypatch.setattr(llm, "complete_chat_tools", DraftTextOnly())
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-nf")
    _assert_problem(out, problems, 3, ws.NO_FILE_TEXT["no_tools"])
    by = {r["kind"]: r for r in out["results"]}
    assert by["draft"]["status"] == "done"  # finished, but did not do what was asked


@pytest.mark.parametrize("path", ["api", "worker"])
def test_picked_tool_turned_off_flips_heading(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    s = factory()
    s.get(M.Skill, "sys-fill_pdf_form").enabled = False  # Produce picks Fill PDF Form; Admin turned it off
    s.commit()
    s.close()
    monkeypatch.setattr(llm, "complete_chat_tools", CleanModel())
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-off")
    _assert_problem(out, problems, 5, "The picked tool (fill a PDF form) is turned off, so it was not used.")


def test_picked_web_tool_off_counts_as_problem() -> None:
    """A stored row whose picked web tool was off (never tried) is a problem too."""
    row = {"kind": "draft", "name": "Draft", "status": "done", "outputs": [{"filename": "a.md"}],
           "web_refused": True, "bound_tools_off": ["web_search"], "tools_refused": [], "tool_runs": []}
    line, problem = ws.stage_parts(1, row)
    assert ws.WEB_PICKED_OFF_TEXT in line and problem is True
    assert ws.run_heading([row]) == ws.HEAD_PROBLEMS
    row_no_flag = {k: v for k, v in row.items()}
    assert "finished with problems" in _ui_message({"results": [row_no_flag]}, "W")["content"]


def test_web_fallback_mirrors_server_for_rows_without_flag() -> None:
    """workflow-run.ts fallback (rows from an older server, no `problem` stamp)."""
    base = {"kind": "research", "name": "Research", "status": "done", "tool_runs": [{"tool": "vault_search", "ok": True}]}
    cases = {
        "ok": (base, "completed"),
        "skill": (base | {"skills_refused": ["Old Pack"]}, "finished with problems"),
        "couldnt": (base | {"tool_runs": [{"tool": "vault_search", "ok": False}]}, "finished with problems"),
        "web": (base | {"web_refused": True}, "finished with problems"),
        "nofile": ({"kind": "draft", "status": "done", "outputs": []}, "finished with problems"),
        "ingest_skill": ({"kind": "ingest", "skill_results": [{"slug": "x", "denied": "off"}], "ok": True},
                         "finished with problems"),
    }
    for label, (row, want) in cases.items():
        got = _ui_message({"results": [row]}, "W")["content"]
        assert got.startswith(f"Workflow **W** {want}."), (label, got)
    # Server stamp wins when present.
    assert _ui_message({"results": [base | {"problem": True}]}, "W")["content"].startswith(
        "Workflow **W** finished with problems.")



@pytest.mark.parametrize("path", ["api", "worker"])
def test_listing_only_research_flips_heading(factory, net, monkeypatch, path) -> None:
    """Research only listed the files (no search, no read): "finished with problems" everywhere."""
    from donna_api import llm

    class ListOnly(CleanModel):
        def __call__(self, *, messages, tools=None, **kw):
            if self._stage(messages) == "research":
                self.calls.append({"stage": "research", "messages": list(messages), "tools": []})
                if not any(m.get("role") == "tool" for m in messages):
                    return {"content": "", "tool_calls": [{"id": "l1", "name": "list_files", "arguments": {}}]}
                return {"content": "", "tool_calls": []}
            return super().__call__(messages=messages, tools=tools, **kw)

    _add_matter_files(factory, 3)
    monkeypatch.setattr(llm, "complete_chat_tools", ListOnly())
    wid = _save_clean(factory)  # every pick on: listing is the only problem
    out, problems = _run(factory, monkeypatch, path, wid, "run-lo")
    _assert_problem(out, problems, 2, "Listed 4 Matter Files but didn't search them.")
    assert "Couldn't" not in out["reply"] and "turned off" not in out["reply"]
    assert sum(1 for r in out["results"] if r["problem"]) == 1
    # Stored run status is left as it was.
    s = factory()
    try:
        rows = s.query(M.WorkflowRun).all()
        assert rows and all(r.status == "completed" for r in rows)
    finally:
        s.close()


def test_web_fallback_listing_only_is_a_problem() -> None:
    listed = {"kind": "research", "name": "Research", "status": "done",
              "tool_runs": [{"tool": "list_files", "ok": True, "matter_files": 4}]}
    assert _ui_message({"results": [listed]}, "W")["content"].startswith("Workflow **W** finished with problems.")
    searched = listed | {"tool_runs": [*listed["tool_runs"], {"tool": "vault_search", "ok": True}]}
    assert _ui_message({"results": [searched]}, "W")["content"].startswith("Workflow **W** completed.")
    line, problem = ws.stage_parts(1, listed)
    assert "Listed 4 Matter Files but didn't search them." in line and problem is True


# --- 0.5.6: a quote counts as a read only when it found a real passage --------------------


class CiteOnly(CleanModel):
    def __init__(self, args: dict, text: str = ""):
        super().__init__()
        self.args = args
        self.text = text

    def __call__(self, *, messages, tools=None, **kw):
        if self._stage(messages) == "research":
            self.calls.append({"stage": "research", "messages": list(messages), "tools": []})
            if not any(m.get("role") == "tool" for m in messages):
                return {"content": "", "tool_calls": [{"id": "c1", "name": "cite", "arguments": self.args}]}
            return {"content": self.text, "tool_calls": []}
        return super().__call__(messages=messages, tools=tools, **kw)


@pytest.mark.parametrize("path", ["api", "worker"])
def test_resolved_cite_counts_as_read_and_completes(factory, net, monkeypatch, path) -> None:
    from donna_api import llm

    monkeypatch.setattr(llm, "complete_chat_tools",
                        CiteOnly({"filename": "supply.txt", "chunk_id": "chunk-1", "quote": CLAUSE}, "It names Victoria."))
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-cr")
    assert _line(out["reply"], 2).startswith("2. Research — done. Read the Matter Files. It names Victoria.")
    assert out["reply"].startswith("Workflow **Governing law** completed.\n"), out["reply"]
    assert problems is False and out["results"][1]["problem"] is False
    assert _ui_message(out, "Governing law")["content"] == out["reply"]


@pytest.mark.parametrize("path", ["api", "worker"])
@pytest.mark.parametrize("args", [
    {"filename": "missing.pdf", "quote": "Nothing like this exists."},
    {"file_id": "nope", "chunk_id": "bogus", "locator": "p9", "quote": "x"},
    {"chunk_id": "chunk-1-other-matter", "quote": "x"},
    {},
])
def test_unresolved_cite_is_not_a_read_and_flips_heading(factory, net, monkeypatch, path, args) -> None:
    from donna_api import llm

    s = factory()  # a real passage, but on another matter: never this run's read
    for row in (
        M.Matter(id="matter-2", org_id="org-1", title="Other", owner_id="user-1"),
        M.File(id="file-2", org_id="org-1", matter_id="matter-2", filename="other.txt", mime="text/plain",
               content_hash="h2", object_key="k2", created_by="user-1"),
        M.Chunk(id="chunk-1-other-matter", file_id="file-2", matter_id="matter-2", ordinal=0, locator="p1",
                text="Other matter text."),
    ):
        s.add(row)
        s.commit()
    s.close()
    monkeypatch.setattr(llm, "complete_chat_tools", CiteOnly(args, "It names Victoria."))
    wid = _save_clean(factory)
    out, problems = _run(factory, monkeypatch, path, wid, "run-cu")
    line = _line(out["reply"], 2)
    assert "Read the Matter Files" not in line and "Searched" not in line
    assert line.startswith("2. Research — done. It answered without searching the Matter Files: It names Victoria.")
    assert "Couldn't quote a source: the passage wasn't found in the Matter Files." in line
    _assert_problem(out, problems, 2, "Couldn't quote a source")
    assert out["results"][1]["tool_runs"] == [{"tool": "cite", "ok": False, "unresolved": True}]


def test_cite_resolved_rules(factory) -> None:
    s = factory()
    try:
        assert ws.cite_resolved(s, "matter-1", "org-1", {"chunk_id": "chunk-1"}) is True
        assert ws.cite_resolved(s, "matter-1", "org-1", {"file_id": "file-1"}) is True
        assert ws.cite_resolved(s, "matter-1", "org-1", {"locator": "library:lib-1"}) is True
        assert ws.cite_resolved(s, "matter-1", "org-2", {"locator": "library:lib-1"}) is False
        assert ws.cite_resolved(s, "matter-1", "org-1", {"file_id": None, "chunk_id": None, "locator": ""}) is False
        assert ws.cite_resolved(s, "matter-1", "org-1", None) is False
        s.get(M.File, "file-1").deleted_at = __import__("datetime").datetime(2026, 1, 1)
        s.flush()
        assert ws.cite_resolved(s, "matter-1", "org-1", {"file_id": "file-1"}) is False
        assert ws.cite_resolved(s, "matter-1", "org-1", {"chunk_id": "chunk-1"}) is False
    finally:
        s.rollback()
        s.close()
