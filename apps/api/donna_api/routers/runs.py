"""Run journal API (/v1). App-authenticated; fail closed; local only; no secrets in responses.

Paths under /journal/runs avoid collision with chat plan approve/reject on /runs/{id}.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.journal import (
    JournalError,
    approve_run,
    cancel_run,
    create_run,
    get_run,
    list_runs,
    propose_demo_run,
    reject_run,
    run_out,
    update_step,
)
from donna_api.workforce import is_workforce_enabled, propose_workforce_run
from donna_api.models import JournalStep
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["runs"])


class StepIn(BaseModel):
    label: str
    detail: str = ""
    order: int | None = None
    status: str = "planned"
    task_class: str = ""
    model_id: str = ""
    route_id: str = ""


class CreateRunIn(BaseModel):
    title: str = ""
    playbook_key: str | None = None
    conversation_id: str | None = None
    model_name: str = ""
    steps: list[StepIn] = Field(default_factory=list)
    propose: bool = False  # stub demo plan when steps empty
    workforce: bool = False  # cw-6: explicit opt-in; default single-agent


class ApproveIn(BaseModel):
    execute: bool = True  # stub execute after approve (cw-1 demo; no LLM egress)


class CancelIn(BaseModel):
    reason: str = ""


class StepPatchIn(BaseModel):
    status: str | None = None
    detail: str | None = None
    label: str | None = None
    model_id: str | None = None
    route_id: str | None = None


def _raise(exc: JournalError) -> None:
    raise HTTPException(status_code=int(exc.status_code or 400), detail=str(exc)) from exc


def _require_run(db: Session, actor: Actor, run_id: str):
    run = get_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if run.org_id and run.org_id != actor.org_id and not actor.has("app_admin"):
        raise HTTPException(status_code=404, detail="run not found")
    _get_matter(db, actor, run.matter_id)
    return run


def _require_edit(db: Session, actor: Actor, matter) -> None:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot mutate runs")
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot mutate runs on this matter")


@router.post("/matters/{matter_id}/runs")
def create_matter_run(
    matter_id: str,
    body: CreateRunIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    _require_edit(db, actor, matter)
    try:
        if body.propose and not body.steps:
            if is_workforce_enabled(body.workforce):
                run = propose_workforce_run(
                    db,
                    matter_id=matter.id,
                    org_id=actor.org_id,
                    created_by=actor.id,
                    conversation_id=body.conversation_id,
                    title=body.title or "Workforce plan",
                    playbook_key=body.playbook_key,
                    model_name=body.model_name,
                    config=config,
                )
                action = "journal.propose_workforce"
            else:
                run = propose_demo_run(
                    db,
                    matter_id=matter.id,
                    org_id=actor.org_id,
                    created_by=actor.id,
                    conversation_id=body.conversation_id,
                    title=body.title or "Proposed plan",
                    playbook_key=body.playbook_key,
                    model_name=body.model_name,
                    config=config,
                )
                action = "journal.propose"
        else:
            if not body.steps:
                raise JournalError("steps required (or set propose=true)", status_code=400)
            run = create_run(
                db,
                matter_id=matter.id,
                org_id=actor.org_id,
                created_by=actor.id,
                title=body.title,
                playbook_key=body.playbook_key,
                conversation_id=body.conversation_id,
                model_name=body.model_name,
                config=config,
                workforce_mode=is_workforce_enabled(body.workforce),
                steps=[
                    {
                        "label": s.label,
                        "detail": s.detail,
                        "order": s.order if s.order is not None else i,
                        "status": s.status,
                        "task_class": s.task_class,
                        "model_id": s.model_id,
                        "route_id": s.route_id,
                    }
                    for i, s in enumerate(body.steps)
                ],
            )
            action = "journal.create"
    except JournalError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, action, "journal_run", run.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run)}


@router.get("/matters/{matter_id}/runs")
def list_matter_runs(
    matter_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    _get_matter(db, actor, matter_id)
    rows = list_runs(db, matter_id)
    return {"runs": [run_out(r) for r in rows]}


@router.get("/journal/runs/{run_id}")
def get_journal_run(
    run_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    run = _require_run(db, actor, run_id)
    return {"run": run_out(run)}


@router.post("/journal/runs/{run_id}/approve")
def approve_journal_run(
    run_id: str,
    body: ApproveIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    run = _require_run(db, actor, run_id)
    matter = _get_matter(db, actor, run.matter_id)
    _require_edit(db, actor, matter)
    body = body or ApproveIn()
    try:
        run = approve_run(db, run, execute_stub=bool(body.execute), config=config)
    except JournalError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "journal.approve", "journal_run", run.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run)}


@router.post("/journal/runs/{run_id}/reject")
def reject_journal_run(
    run_id: str,
    body: CancelIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    run = _require_run(db, actor, run_id)
    matter = _get_matter(db, actor, run.matter_id)
    _require_edit(db, actor, matter)
    body = body or CancelIn()
    try:
        run = reject_run(db, run, reason=body.reason)
    except JournalError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "journal.reject", "journal_run", run.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run)}


@router.post("/journal/runs/{run_id}/cancel")
def cancel_journal_run(
    run_id: str,
    body: CancelIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    run = _require_run(db, actor, run_id)
    matter = _get_matter(db, actor, run.matter_id)
    _require_edit(db, actor, matter)
    body = body or CancelIn()
    try:
        run = cancel_run(db, run, reason=body.reason)
    except JournalError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "journal.cancel", "journal_run", run.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run)}


@router.patch("/journal/runs/{run_id}/steps/{step_id}")
def patch_journal_step(
    run_id: str,
    step_id: str,
    body: StepPatchIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    run = _require_run(db, actor, run_id)
    matter = _get_matter(db, actor, run.matter_id)
    _require_edit(db, actor, matter)
    step = db.get(JournalStep, step_id)
    if step is None or step.run_id != run.id:
        raise HTTPException(status_code=404, detail="step not found")
    if (
        body.status is None
        and body.detail is None
        and body.label is None
        and body.model_id is None
        and body.route_id is None
    ):
        raise HTTPException(status_code=400, detail="no fields to update")
    try:
        update_step(
            db,
            run,
            step,
            status=body.status,
            detail=body.detail,
            label=body.label,
            model_id=body.model_id,
            route_id=body.route_id,
        )
    except JournalError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "journal.step_update", "journal_step", step.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run)}
