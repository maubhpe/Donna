"""Counsel tool-loop routes. Plan-approve UI stays on /plan and /runs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.assistant import KIND_ASSISTANT, resume_assistant_turn, run_assistant_turn
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import AgentRun
from donna_api.routers.matters import _get_matter

router = APIRouter(tags=["assistant"])


class AssistantIn(BaseModel):
    text: str
    conversation_id: str | None = None
    require_approve_writes: bool = False
    library_retrieval: bool = False
    library_key: str = ""
    library_id: str = ""
    library_keys: list[str] = []
    library_ids: list[str] = []


class ResumeIn(BaseModel):
    approve: bool = True


@router.post("/matters/{matter_id}/assistant")
def counsel_turn(
    matter_id: str,
    body: AssistantIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot run Counsel")
    matter = _get_matter(db, actor, matter_id)
    try:
        view = run_assistant_turn(
            db,
            config,
            matter=matter,
            org_id=actor.org_id,
            actor_id=actor.id,
            query=body.text,
            conversation_id=body.conversation_id,
            require_approve_writes=body.require_approve_writes,
            library_retrieval=bool(
                body.library_retrieval
                or body.library_key
                or body.library_id
                or body.library_keys
                or body.library_ids
            ),
            library_key=(body.library_key or "").strip(),
            library_id=(body.library_id or "").strip(),
            library_keys=list(body.library_keys or []),
            library_ids=list(body.library_ids or []),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return view


@router.post("/assistant/runs/{run_id}/resume")
def resume_counsel(
    run_id: str,
    body: ResumeIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot approve writes")
    run = db.get(AgentRun, run_id)
    if run is None or run.kind != KIND_ASSISTANT:
        raise HTTPException(status_code=404, detail="assistant run not found")
    _get_matter(db, actor, run.matter_id)
    body = body or ResumeIn()
    try:
        view = resume_assistant_turn(
            db,
            config,
            run,
            actor_id=actor.id,
            approve_pending=bool(body.approve),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return view
