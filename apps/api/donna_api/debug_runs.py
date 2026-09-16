"""Admin Debug (CH4): org-scoped recent runs for Administration → Skills → Debug.

Local-only, app_admin. Donna-owned journal/agent/workflow rows — no host disk dumps.
Secrets redacted. Paths are /v1 local; no public cloud URLs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from donna_api.models import AgentRun, AgentTask, JournalRun, Matter, TaskEvent, Workflow, WorkflowRun

FAILED_STATUSES = frozenset({"failed", "error", "cancelled", "rejected"})
SOURCES = frozenset({"agent", "journal", "workflow"})
_SECRET_FRAGMENTS = (
    "api_key",
    "apikey",
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "csrf",
    "private_key",
    "access_key",
)
_PAYLOAD_STR_CAP = 8000

# Hardcoded LA function endpoints (localhost/private). Runtime ids stay placeholders.
LA_FUNCTIONS: list[dict[str, Any]] = [
    {
        "id": "prompts",
        "label": "Prompts",
        "method": "POST",
        "path": "/v1/matters/{matter_id}/chat",
        "body": {
            "text": "{prompt}",
            "conversation_id": None,
            "run": True,
            "workforce": False,
            "model_name": "",
        },
    },
    {
        "id": "playbooks",
        "label": "Playbook",
        "method": "POST",
        "path": "/v1/matters/{matter_id}/playbooks/{key}/run",
        "body": {"conversation_id": None, "model_name": "", "title": ""},
    },
    {
        "id": "workflows",
        "label": "Workflow",
        "method": "POST",
        "path": "/v1/workflows/{workflow_id}/run",
        "body": {"matter_id": "{matter_id}"},
    },
    {
        "id": "fill",
        "label": "Fill",
        "method": "POST",
        "path": "/v1/tools/invoke",
        "body": {
            "name": "fill_pdf_form",
            "matter_id": "{matter_id}",
            "file_id": "{file_id}",
            "filename": "",
            "fields": {},
        },
    },
    {
        "id": "preview",
        "label": "Preview",
        "method": "GET",
        "path": "/v1/files/{file_id}/bytes",
        "body": None,
    },
]


def _iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _loads(raw: str | None) -> Any:
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    if isinstance(data, (dict, list)):
        return data
    return {}


def redact(value: Any) -> Any:
    """Strip secret-shaped keys. Cap long strings. Never invent cloud hosts."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, inner in value.items():
            lowered = str(key).lower().replace("-", "_")
            if any(frag in lowered for frag in _SECRET_FRAGMENTS):
                out[key] = "[redacted]"
            else:
                out[key] = redact(inner)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str) and len(value) > _PAYLOAD_STR_CAP:
        return value[:_PAYLOAD_STR_CAP] + "…"
    return value


def _failed(status: str) -> bool:
    return (status or "").strip().lower() in FAILED_STATUSES


def _matter_map(db: Session, org_id: str, ids: set[str]) -> dict[str, Matter]:
    if not ids:
        return {}
    rows = (
        db.query(Matter)
        .filter(Matter.org_id == org_id, Matter.id.in_(list(ids)))
        .all()
    )
    return {m.id: m for m in rows}


def _agent_summary(run: AgentRun, matter: Matter | None) -> dict[str, Any]:
    status = run.status or ""
    title = (run.summary or "").strip() or (run.kind or "agent")
    return {
        "id": run.id,
        "source": "agent",
        "kind": run.kind or "chat",
        "status": status,
        "title": title,
        "matter_id": run.matter_id,
        "matter_title": (matter.title if matter else "") or "",
        "created_at": _iso(run.created_at),
        "failed": _failed(status),
    }


def _journal_summary(run: JournalRun, matter: Matter | None) -> dict[str, Any]:
    status = run.status or ""
    title = (run.title or "").strip() or (run.playbook_key or "journal")
    return {
        "id": run.id,
        "source": "journal",
        "kind": "journal",
        "status": status,
        "title": title,
        "matter_id": run.matter_id,
        "matter_title": (matter.title if matter else "") or "",
        "created_at": _iso(run.created_at),
        "failed": _failed(status),
    }


def _workflow_summary(run: WorkflowRun, wf: Workflow | None, matter: Matter | None) -> dict[str, Any]:
    status = run.status or ""
    title = (wf.name if wf else "") or "workflow"
    return {
        "id": run.id,
        "source": "workflow",
        "kind": "workflow",
        "status": status,
        "title": title,
        "matter_id": run.matter_id,
        "matter_title": (matter.title if matter else "") or "",
        "created_at": _iso(run.created_at),
        "failed": _failed(status),
    }


def list_debug_runs(
    db: Session,
    *,
    org_id: str,
    failed_only: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    cap = max(1, min(int(limit or 50), 100))
    fetch_n = cap * 3

    agent_rows = (
        db.query(AgentRun)
        .join(Matter, Matter.id == AgentRun.matter_id)
        .filter(Matter.org_id == org_id)
        .order_by(AgentRun.created_at.desc())
        .limit(fetch_n)
        .all()
    )
    journal_rows = (
        db.query(JournalRun)
        .filter(JournalRun.org_id == org_id)
        .order_by(JournalRun.created_at.desc())
        .limit(fetch_n)
        .all()
    )
    workflow_rows = (
        db.query(WorkflowRun)
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .filter(Workflow.org_id == org_id)
        .order_by(WorkflowRun.created_at.desc())
        .limit(fetch_n)
        .all()
    )

    matter_ids = {r.matter_id for r in agent_rows if r.matter_id}
    matter_ids |= {r.matter_id for r in journal_rows if r.matter_id}
    matter_ids |= {r.matter_id for r in workflow_rows if r.matter_id}
    matters = _matter_map(db, org_id, matter_ids)

    wf_ids = {r.workflow_id for r in workflow_rows}
    workflows = {}
    if wf_ids:
        workflows = {
            w.id: w
            for w in db.query(Workflow).filter(Workflow.id.in_(list(wf_ids)), Workflow.org_id == org_id).all()
        }

    items: list[dict[str, Any]] = []
    for run in agent_rows:
        items.append(_agent_summary(run, matters.get(run.matter_id)))
    for run in journal_rows:
        items.append(_journal_summary(run, matters.get(run.matter_id)))
    for run in workflow_rows:
        items.append(_workflow_summary(run, workflows.get(run.workflow_id), matters.get(run.matter_id)))

    if failed_only:
        items = [row for row in items if row.get("failed")]

    items.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return items[:cap]


def _agent_detail(db: Session, run: AgentRun, matter: Matter | None) -> dict[str, Any]:
    tasks = (
        db.query(AgentTask)
        .filter(AgentTask.matter_id == run.matter_id)
        .order_by(AgentTask.created_at.asc())
        .all()
    )
    # Prefer tasks tied to this run via parent_id / payload parent_run_id / instruction window.
    tied: list[AgentTask] = []
    for task in tasks:
        payload = _loads(task.payload_json)
        parent = str(payload.get("parent_run_id") or "")
        if parent == run.id or (run.conversation_id and task.conversation_id == run.conversation_id):
            tied.append(task)
    if not tied:
        # Fall back to recent tasks on the same conversation, else none (don't leak other runs).
        if run.conversation_id:
            tied = [t for t in tasks if t.conversation_id == run.conversation_id][-24:]
        else:
            tied = []

    task_ids = [t.id for t in tied]
    events: list[TaskEvent] = []
    if task_ids:
        events = (
            db.query(TaskEvent)
            .filter(TaskEvent.task_id.in_(task_ids))
            .order_by(TaskEvent.created_at.asc())
            .all()
        )

    tools: list[dict[str, Any]] = []
    seen: set[str] = set()
    for task in tied:
        payload = _loads(task.payload_json)
        for name in payload.get("tools") or []:
            key = f"task:{task.id}:{name}"
            if key in seen:
                continue
            seen.add(key)
            tools.append({"name": str(name), "status": task.status or "", "task_id": task.id})
        if task.worker_type and f"worker:{task.id}" not in seen:
            seen.add(f"worker:{task.id}")
            tools.append(
                {
                    "name": task.worker_type,
                    "status": task.status or "",
                    "task_id": task.id,
                    "kind": "worker",
                }
            )
    for ev in events:
        payload = _loads(ev.payload_json)
        name = str(payload.get("tool") or payload.get("name") or ev.kind or "event")
        tools.append(
            {
                "name": name,
                "status": str(payload.get("status") or ev.kind or ""),
                "task_id": ev.task_id,
                "kind": ev.kind,
            }
        )

    components = [
        {
            "id": t.id,
            "worker_type": t.worker_type or "",
            "instruction": t.instruction or "",
            "status": t.status or "",
            "result": redact(_loads(t.result_json)),
        }
        for t in tied
    ]
    request = redact(_loads(run.payload_json))
    result = redact(_loads(run.result_json))
    error = ""
    if isinstance(result, dict):
        error = str(result.get("error") or result.get("detail") or "")
    if _failed(run.status or "") and not error:
        error = run.status or "failed"

    return {
        **_agent_summary(run, matter),
        "request": request,
        "tools": tools,
        "components": components,
        "error": error,
        "conversation_id": run.conversation_id or "",
    }


def _journal_detail(db: Session, run: JournalRun, matter: Matter | None) -> dict[str, Any]:
    from donna_api.journal import run_out

    view = redact(run_out(run))
    steps = list(view.get("steps") or [])
    tools = [
        {
            "name": str(s.get("label") or s.get("task_class") or "step"),
            "status": str(s.get("status") or ""),
            "task_class": str(s.get("task_class") or ""),
            "model_id": str(s.get("model_id") or ""),
            "route_id": str(s.get("route_id") or ""),
        }
        for s in steps
        if isinstance(s, dict)
    ]
    error = ""
    if _failed(run.status or ""):
        for step in steps:
            if isinstance(step, dict) and _failed(str(step.get("status") or "")):
                error = str(step.get("detail") or step.get("status") or "failed")
                break
        error = error or (run.status or "failed")
    request = {
        "id": run.id,
        "title": run.title or "",
        "playbook_key": run.playbook_key,
        "model_name": run.model_name or "",
        "workforce_mode": bool(getattr(run, "workforce_mode", False)),
        "conversation_id": run.conversation_id,
        "status": run.status,
    }
    return {
        **_journal_summary(run, matter),
        "request": redact(request),
        "tools": tools,
        "components": steps,
        "error": error,
        "conversation_id": run.conversation_id or "",
    }


def _workflow_detail(db: Session, run: WorkflowRun, wf: Workflow | None, matter: Matter | None) -> dict[str, Any]:
    definition = redact(_loads(wf.definition if wf else "{}"))
    result = redact(_loads(run.result_json))
    steps = []
    if isinstance(definition, dict):
        steps = list(definition.get("steps") or [])
    tools: list[dict[str, Any]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        for name in list(step.get("tools") or []):
            tools.append({"name": str(name), "status": "", "kind": "tool", "stage": str(step.get("name") or step.get("kind") or "")})
        for name in list(step.get("skills") or []):
            tools.append({"name": str(name), "status": "", "kind": "skill", "stage": str(step.get("name") or step.get("kind") or "")})
    if isinstance(result, list):
        result_rows = [row for row in result if isinstance(row, dict)]
        error = ""
    elif isinstance(result, dict):
        result_rows = [row for row in (result.get("results") or []) if isinstance(row, dict)]
        error = str(result.get("error") or result.get("detail") or "")
    else:
        result_rows = []
        error = ""
    for row in result_rows:
        for name in list(row.get("tools") or []):
            tools.append({"name": str(name), "status": "ran", "kind": "tool"})
        for name in list(row.get("skills") or []):
            tools.append({"name": str(name), "status": "ran" if row.get("ok") else "denied", "kind": "skill"})
    if _failed(run.status or "") and not error:
        error = run.status or "failed"
    request = {
        "workflow_id": run.workflow_id,
        "workflow_name": wf.name if wf else "",
        "matter_id": run.matter_id,
        "definition": definition,
    }
    components = result_rows if result_rows else result
    return {
        **_workflow_summary(run, wf, matter),
        "request": redact(request),
        "tools": tools,
        "components": components if components is not None else [],
        "error": error,
        "conversation_id": "",
    }


def get_debug_run(db: Session, *, org_id: str, run_id: str, source: str) -> dict[str, Any]:
    kind = (source or "").strip().lower()
    if kind not in SOURCES:
        raise HTTPException(status_code=400, detail="source must be agent, journal, or workflow")
    if kind == "agent":
        run = db.get(AgentRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        matter = db.get(Matter, run.matter_id)
        if matter is None or matter.org_id != org_id:
            raise HTTPException(status_code=404, detail="run not found")
        return _agent_detail(db, run, matter)
    if kind == "journal":
        run = db.get(JournalRun, run_id)
        if run is None or run.org_id != org_id:
            raise HTTPException(status_code=404, detail="run not found")
        matter = db.get(Matter, run.matter_id)
        if matter is not None and matter.org_id != org_id:
            raise HTTPException(status_code=404, detail="run not found")
        return _journal_detail(db, run, matter)
    run = db.get(WorkflowRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    wf = db.get(Workflow, run.workflow_id)
    if wf is None or wf.org_id != org_id:
        raise HTTPException(status_code=404, detail="run not found")
    matter = db.get(Matter, run.matter_id)
    if matter is not None and matter.org_id != org_id:
        raise HTTPException(status_code=404, detail="run not found")
    return _workflow_detail(db, run, wf, matter)
