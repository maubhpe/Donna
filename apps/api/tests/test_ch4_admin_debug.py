"""CH4 Admin Debug: org-scoped runs, redaction, Skills→Debug locks (not lawyer nav / not LA chip)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.debug_runs import (  # noqa: E402
    LA_FUNCTIONS,
    get_debug_run,
    list_debug_runs,
    redact,
)
from donna_api.models import (  # noqa: E402
    AgentRun,
    AgentTask,
    Base,
    JournalRun,
    JournalStep,
    Matter,
    Org,
    User,
    Workflow,
    WorkflowRun,
)


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    session.add_all(
        [
            Org(id="org-1", name="A"),
            Org(id="org-2", name="B"),
            User(id="u-1", org_id="org-1", email="a@example.com", display_name="A", password_hash="x"),
            User(id="u-2", org_id="org-2", email="b@example.com", display_name="B", password_hash="x"),
            Matter(id="m-1", org_id="org-1", title="Alpha", owner_id="u-1"),
            Matter(id="m-2", org_id="org-2", title="Beta", owner_id="u-2"),
        ]
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_redact_strips_secret_keys() -> None:
    out = redact(
        {
            "text": "hello",
            "api_key": "sk-live",
            "nested": {"Authorization": "Bearer x", "ok": 1},
            "password": "secret",
        }
    )
    assert out["text"] == "hello"
    assert out["api_key"] == "[redacted]"
    assert out["password"] == "[redacted]"
    assert out["nested"]["Authorization"] == "[redacted]"
    assert out["nested"]["ok"] == 1


def test_la_functions_are_local_v1_paths() -> None:
    ids = [f["id"] for f in LA_FUNCTIONS]
    assert ids == ["prompts", "playbooks", "workflows", "fill", "preview"]
    for row in LA_FUNCTIONS:
        path = row["path"]
        assert path.startswith("/v1/")
        assert "http://" not in path
        assert "https://" not in path
        assert "openai.com" not in path.lower()
        assert "amazonaws.com" not in path.lower()


def test_list_and_detail_org_scoped(db: Session) -> None:
    db.add(
        AgentRun(
            id="ar-1",
            matter_id="m-1",
            conversation_id=None,
            status="completed",
            summary="Chat turn",
            kind="chat",
            payload_json=json.dumps({"text": "summarise", "api_key": "sk-leak"}),
            result_json="{}",
        )
    )
    db.add(
        AgentRun(
            id="ar-2",
            matter_id="m-2",
            status="failed",
            summary="Other org",
            kind="chat",
            payload_json="{}",
            result_json="{}",
        )
    )
    jr = JournalRun(
        id="jr-1",
        org_id="org-1",
        matter_id="m-1",
        status="failed",
        title="Playbook NDA",
        playbook_key="nda",
        created_by="u-1",
        model_name="local",
    )
    db.add(jr)
    db.flush()
    db.add(JournalStep(run_id=jr.id, ordinal=0, label="Research", status="failed", detail="timeout"))
    db.add(
        Workflow(
            id="wf-1",
            org_id="org-1",
            name="Intake",
            enabled=True,
            definition=json.dumps({"steps": [{"kind": "research", "name": "Scan", "tools": ["vault_search"]}]}),
        )
    )
    db.flush()
    db.add(
        WorkflowRun(
            id="wr-1",
            workflow_id="wf-1",
            matter_id="m-1",
            status="completed",
            result_json=json.dumps([{"kind": "research", "tools": ["vault_search"], "ok": True}]),
        )
    )
    db.commit()

    rows = list_debug_runs(db, org_id="org-1", limit=50)
    ids = {r["id"] for r in rows}
    assert "ar-1" in ids
    assert "jr-1" in ids
    assert "wr-1" in ids
    assert "ar-2" not in ids

    failed = list_debug_runs(db, org_id="org-1", failed_only=True, limit=50)
    assert {r["id"] for r in failed} == {"jr-1"}

    agent = get_debug_run(db, org_id="org-1", run_id="ar-1", source="agent")
    assert agent["request"]["text"] == "summarise"
    assert agent["request"]["api_key"] == "[redacted]"
    assert "tools" in agent and "components" in agent

    journal = get_debug_run(db, org_id="org-1", run_id="jr-1", source="journal")
    assert journal["failed"] is True
    assert journal["error"]
    assert journal["tools"][0]["name"] == "Research"

    wf = get_debug_run(db, org_id="org-1", run_id="wr-1", source="workflow")
    assert any(t["name"] == "vault_search" for t in wf["tools"])
    assert wf["components"]

    with pytest.raises(HTTPException) as exc:
        get_debug_run(db, org_id="org-1", run_id="ar-2", source="agent")
    assert exc.value.status_code == 404


def test_agent_tools_from_tasks(db: Session) -> None:
    db.add(
        AgentRun(
            id="ar-3",
            matter_id="m-1",
            conversation_id="c-1",
            status="completed",
            summary="Tools",
            kind="chat",
            payload_json=json.dumps({"text": "cite this"}),
            result_json="{}",
        )
    )
    db.add(
        AgentTask(
            id="t-1",
            matter_id="m-1",
            conversation_id="c-1",
            worker_type="retriever",
            instruction="search",
            status="completed",
            payload_json=json.dumps({"tools": ["vault_search"], "parent_run_id": "ar-3"}),
            result_json="{}",
        )
    )
    db.commit()
    detail = get_debug_run(db, org_id="org-1", run_id="ar-3", source="agent")
    names = {t["name"] for t in detail["tools"]}
    assert "vault_search" in names
    assert detail["components"]


def test_ch4_ui_nav_and_chip_locks() -> None:
    shell = (REPO / "apps" / "web-next" / "lib" / "shell.tsx").read_text()
    la = (REPO / "apps" / "web-next" / "lib" / "legal-assistant.tsx").read_text()
    panes = (REPO / "apps" / "web-next" / "lib" / "panes.tsx").read_text()
    debug_ui = (REPO / "apps" / "web-next" / "lib" / "admin-debug.tsx").read_text()

    nav = shell.split("<nav className=\"rail-nav\">", 1)[1].split("</nav>", 1)[0]
    assert "Debug" not in nav
    assert "Legal Assistant" in nav
    assert "Matters" in nav
    assert 'label="Skills"' not in nav
    assert "admin-skills" not in nav

    assert "AdminDebugPane" in panes
    assert "<AdminDebugPane" in panes
    assert 'case "admin-debug"' in panes
    assert "AdminDebugStage" in debug_ui
    assert "AdminSkillsPane" not in debug_ui
    assert 'TabsTrigger value="debug"' not in debug_ui
    assert "go(\"admin-debug\")" in shell or "go('admin-debug')" in shell
    # Admin rail peer of Skills (below Skills in Administration menu)
    skills_idx = shell.find('go("admin-skills")')
    debug_idx = shell.find('go("admin-debug")')
    assert skills_idx > 0 and debug_idx > skills_idx

    # Five-chip rule (product-rules.md → Composer chips, 0.5.4): order in the composer matches.
    rules = (REPO / "docs" / "internal" / "product-rules.md").read_text()
    rule_list = rules.split("## Composer chips", 1)[1].split("## ", 1)[0]
    expected = re.findall(r"^\d+\. \*\*(.+?)\*\*", rule_list, flags=re.M)
    assert expected == ["Prompts", "Playbook", "Workflow", "Use Library", "Fill PDF Form"]
    chips = la.split('aria-label="Quick actions"', 1)[1].split("chat-composer-box", 1)[0]
    found = re.findall(r'aria-label="(Prompts|Playbook|Workflow|Use Library|Fill PDF Form)"', chips)
    assert found == expected
    # Preview is not a chip and has no composer button (sheet parked in code).
    assert 'aria-label="Preview"' not in la
    assert "Debug: {" in la or "Debug: {debugOn" in la
    assert 'className="donna-select-chip"\n            aria-label="Debug"' not in la
    assert "AdminDebug" not in la
    assert "admin-debug" not in la
