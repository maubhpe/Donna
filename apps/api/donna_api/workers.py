"""Specialist worker turns. Per-worker model fallback uses the same assert_allowed gate."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from donna_shared.egress import EgressDenied
from donna_shared.gateway import assert_gateway_endpoint
from donna_shared.inference import InferenceNotConfigured

WORKER_TYPES = ("retriever", "reviewer", "challenger", "drafter", "tabular_extractor", "researcher")


class WorkerDenied(RuntimeError):
    pass


def assert_worker_endpoints(config: dict, primary_url: str = "", fallback_url: str = "") -> None:
    """Primary and fallback both pass assert_allowed post-rewrite. Fail-closed if empty when set."""
    if (primary_url or "").strip():
        try:
            assert_gateway_endpoint(primary_url, config)
        except InferenceNotConfigured as exc:
            raise EgressDenied(str(exc)) from exc
    if (fallback_url or "").strip():
        try:
            assert_gateway_endpoint(fallback_url, config)
        except InferenceNotConfigured as exc:
            raise EgressDenied(str(exc)) from exc


def agent_endpoints(db: Session, config: dict, agent: Any) -> tuple[str, str]:
    from donna_api.models import Provider

    inf = config.get("inference") or {}
    primary = ""
    fallback = ""
    if getattr(agent, "provider_id", None):
        p = db.get(Provider, agent.provider_id)
        if p and p.enabled:
            primary = p.base_url or ""
    if not primary:
        primary = str(inf.get("base_url") or "")
    if getattr(agent, "fallback_provider_id", None):
        fp = db.get(Provider, agent.fallback_provider_id)
        if fp and fp.enabled:
            fallback = fp.base_url or ""
    return primary, fallback


def bind_and_gate(db: Session, config: dict, agent: Any) -> tuple[str, str]:
    primary, fallback = agent_endpoints(db, config, agent)
    assert_worker_endpoints(config, primary, fallback)
    return primary, fallback


def record_event(db: Session, task_id: str, kind: str, payload: dict) -> dict:
    from donna_api.models import TaskEvent

    ev = TaskEvent(task_id=task_id, kind=kind, payload_json=json.dumps(payload))
    db.add(ev)
    db.flush()
    return {"type": kind, **payload}


def _worker_for(db: Session, task: Any):
    from donna_api.models import Agent

    if task.worker_id:
        worker = db.get(Agent, task.worker_id)
        if worker is not None:
            return worker
    return (
        db.query(Agent)
        .filter(Agent.worker_type == task.worker_type, Agent.kind == "worker", Agent.enabled.is_(True))
        .first()
    )


def execute_specialist_turn(db: Session, config: dict, task: Any, actor: Any = None) -> tuple[dict, list[dict]]:
    """Run Retriever / Reviewer / Drafter / Researcher. Closed tools only."""
    from donna_api.models import Output
    from donna_api.tools import ToolDenied, assert_tool_allowed

    worker = _worker_for(db, task)
    if worker is None:
        raise WorkerDenied(f"no worker for type {task.worker_type}")

    try:
        payload_preview = json.loads(task.payload_json or "{}")
    except json.JSONDecodeError:
        payload_preview = {}
    requested_tools = payload_preview.get("tools") or []
    if requested_tools:
        for tool in requested_tools:
            try:
                assert_tool_allowed(str(tool))
            except ToolDenied as exc:
                raise WorkerDenied(str(exc)) from exc

    events: list[dict] = []
    try:
        bind_and_gate(db, config, worker)
    except EgressDenied as exc:
        events.append(record_event(db, task.id, "error", {"error": str(exc)}))
        task.status = "failed"
        task.result_json = json.dumps({"error": str(exc)})
        return {"error": str(exc)}, events

    worker.idle = False
    task.status = "running"
    if not task.worker_id:
        task.worker_id = worker.id
    events.append(record_event(db, task.id, "assign", {"worker": worker.name, "worker_type": worker.worker_type}))

    wtype = (worker.worker_type or task.worker_type or "").lower()
    instruction = task.instruction or ""
    result: dict[str, Any] = {"worker": worker.name, "worker_type": wtype}

    if wtype == "retriever":
        assert_tool_allowed("vault_search")
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "start"}))
        from donna_api.retrieve import hybrid_retrieve

        hits = hybrid_retrieve(db, config, task.matter_id, instruction or "matter", 8)
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "end", "n": len(hits)}))
        events.append(record_event(db, task.id, "tool", {"tool": "cite", "status": "end"}))
        result["hits"] = hits
        result["citations_required"] = True
    elif wtype == "reviewer":
        from donna_api.models import ReviewTable
        from donna_api.review_tables import run_review

        payload: dict = {}
        try:
            payload = json.loads(task.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        table = None
        if payload.get("review_table_id"):
            table = db.get(ReviewTable, payload["review_table_id"])
        if table is None:
            table = db.query(ReviewTable).filter(ReviewTable.matter_id == task.matter_id).first()
        if table is None:
            result["rows"] = []
            result["note"] = "no review table; create one with a column schema"
        else:
            result["rows"] = run_review(db, table, config=config)
            result["table_id"] = table.id
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "end"}))
    elif wtype == "drafter":
        assert_tool_allowed("write_output")
        events.append(record_event(db, task.id, "tool", {"tool": "write_output", "status": "start"}))
        out = Output(matter_id=task.matter_id, filename="draft.txt", mime="text/plain")
        db.add(out)
        db.flush()
        events.append(record_event(db, task.id, "tool", {"tool": "write_output", "status": "end", "output_id": out.id}))
        result["output"] = {"id": out.id, "filename": out.filename}
    elif wtype == "tabular_extractor":
        from donna_api.models import ReviewTable
        from donna_api.review_tables import run_review

        payload = {}
        try:
            payload = json.loads(task.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        table = None
        if payload.get("review_table_id"):
            table = db.get(ReviewTable, payload["review_table_id"])
        if table is None:
            table = db.query(ReviewTable).filter(ReviewTable.matter_id == task.matter_id).first()
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "start"}))
        if table is None:
            result["rows"] = []
            result["note"] = "no review table; create one with a column schema"
        else:
            result["rows"] = run_review(db, table, config=config)
            result["table_id"] = table.id
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "end"}))
    elif wtype == "challenger":
        from donna_harness.challenger import challenge_draft

        payload = {}
        try:
            payload = json.loads(task.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        draft = str(payload.get("draft_text") or instruction or "")
        mode = str(payload.get("challenge_mode") or "flag")
        challenged = challenge_draft(draft, mode=mode)
        result["challenge"] = challenged.to_dict()
        result["text"] = challenged.cleaned
        result["flagged"] = challenged.flagged
        result["stripped"] = challenged.stripped
        events.append(
            record_event(
                db,
                task.id,
                "tool",
                {
                    "tool": "cite",
                    "status": "end",
                    "verified": challenged.verified_count,
                    "unverified": challenged.unverified_count,
                },
            )
        )
    elif wtype == "researcher":
        from donna_api.models import Skill
        from donna_api.retrieve import hybrid_retrieve
        from donna_api.skills_exec import SkillDenied, assert_skill_runnable

        skill = db.query(Skill).filter(Skill.slug == "web_search").first()
        if skill is not None:
            try:
                assert_skill_runnable(skill, actor, config)
            except SkillDenied:
                pass
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "start"}))
        hits = hybrid_retrieve(db, config, task.matter_id, instruction or "research", 8)
        events.append(record_event(db, task.id, "tool", {"tool": "vault_search", "status": "end", "n": len(hits)}))
        result["hits"] = hits
        result["web_search"] = "off"
    else:
        raise WorkerDenied(f"unknown worker type: {wtype}")

    task.status = "completed"
    task.result_json = json.dumps(result, default=str)
    events.append(record_event(db, task.id, "done", {"status": "completed"}))
    return result, events
