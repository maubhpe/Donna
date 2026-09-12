from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import Agent, AgentTask, TaskEvent
from donna_api.routers.matters import _get_matter
from donna_api.tools import ToolDenied, assert_tool_allowed
from donna_api.workers import WORKER_TYPES, WorkerDenied, execute_specialist_turn

router = APIRouter(tags=["tasks"])


class TaskIn(BaseModel):
    worker_type: str
    instruction: str = ""
    conversation_id: str | None = None
    worker_id: str | None = None
    payload: dict | None = None
    run: bool = True


def _task_out(t: AgentTask) -> dict:
    return {
        "id": t.id,
        "matter_id": t.matter_id,
        "worker_type": t.worker_type,
        "worker_id": t.worker_id,
        "instruction": t.instruction,
        "status": t.status,
        "result": _loads(t.result_json),
    }


def _loads(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {"value": data}
    except json.JSONDecodeError:
        return {}


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.get("/matters/{matter_id}/tasks")
def list_tasks(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    rows = db.query(AgentTask).filter(AgentTask.matter_id == matter_id).all()
    return {"tasks": [_task_out(t) for t in rows]}


@router.post("/matters/{matter_id}/tasks")
def create_task(
    matter_id: str,
    body: TaskIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="cannot assign workers")
    wtype = body.worker_type.strip().lower()
    if wtype not in WORKER_TYPES:
        raise HTTPException(status_code=400, detail=f"worker_type must be one of {list(WORKER_TYPES)}")
    for tool in list((body.payload or {}).get("tools") or []):
        try:
            assert_tool_allowed(str(tool))
        except ToolDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    cos = (
        db.query(Agent)
        .filter(Agent.org_id == actor.org_id, Agent.kind.in_(["legal_assistant", "chief_of_staff"]), Agent.enabled.is_(True))
        .first()
    )
    worker = None
    if body.worker_id:
        worker = db.get(Agent, body.worker_id)
    if worker is None:
        worker = (
            db.query(Agent)
            .filter(Agent.org_id == actor.org_id, Agent.kind == "worker", Agent.worker_type == wtype, Agent.enabled.is_(True))
            .first()
        )
    task = AgentTask(
        matter_id=matter.id,
        conversation_id=body.conversation_id,
        assigned_by_agent_id=cos.id if cos else None,
        worker_id=worker.id if worker else None,
        worker_type=wtype,
        instruction=body.instruction,
        status="queued",
        payload_json=json.dumps(body.payload or {}),
    )
    db.add(task)
    db.flush()
    events: list[dict] = []
    result: dict = {}
    if body.run:
        try:
            result, events = execute_specialist_turn(db, config, task, actor)
        except WorkerDenied as exc:
            msg = str(exc)
            code = 403 if any(k in msg for k in ("off", "tool", "web_search", "fetch_url")) else 400
            raise HTTPException(status_code=code, detail=msg) from exc
    audit(db, actor.id, actor.org_id, "task.assign", "agent_task", task.id, wtype)
    db.commit()
    if not body.run:
        from donna_api.jobs import enqueue_agent_task

        enqueue_agent_task(task.id)
    return {"task": _task_out(task), "events": events, "result": result}


@router.get("/tasks/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    task = db.get(AgentTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    _get_matter(db, actor, task.matter_id)
    evs = db.query(TaskEvent).filter(TaskEvent.task_id == task.id).all()
    return {
        "task": _task_out(task),
        "events": [{"kind": e.kind, **_loads(e.payload_json)} for e in evs],
    }


@router.post("/tasks/{task_id}/run")
def run_task(
    task_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
):
    task = db.get(AgentTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    _get_matter(db, actor, task.matter_id)

    def gen():
        try:
            result, events = execute_specialist_turn(db, config, task, actor)
        except WorkerDenied as exc:
            yield _sse({"type": "error", "error": str(exc)})
            return
        for ev in events:
            yield _sse(ev)
        db.commit()
        yield _sse({"type": "done", "task_id": task.id, "result": result})

    return StreamingResponse(gen(), media_type="text/event-stream")
