"""Playbook catalog + start-run API (Phase 5). Issues/redline/memo; local-only; no auto-promote."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.journal import JournalError, run_out
from donna_api.playbooks import (
    PlaybookError,
    get_playbook,
    load_playbooks,
    propose_playbook_run,
    resolve_slash_playbook,
)
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["playbooks"])


class StartPlaybookIn(BaseModel):
    conversation_id: str | None = None
    model_name: str = ""
    title: str = ""
    workforce: bool = False  # cw-6: tag journal run; playbook steps unchanged


class ResolveIn(BaseModel):
    text: str = ""


def _require_edit(db: Session, actor: Actor, matter) -> None:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot start playbooks")
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot start playbooks on this matter")


@router.get("/playbooks")
def list_playbooks(
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    _ = db, actor  # auth gate only
    rows = load_playbooks(config)
    return {"playbooks": [p.to_dict() for p in rows]}


@router.get("/playbooks/{key}")
def get_playbook_api(
    key: str,
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    _ = actor
    pb = get_playbook(key, config)
    if pb is None:
        raise HTTPException(status_code=404, detail="playbook not found")
    return {"playbook": pb.to_dict()}


@router.post("/playbooks/resolve")
def resolve_playbook_intent(
    body: ResolveIn,
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """Resolve `/nda` / `/playbook` composer text to a catalog entry (no side effects)."""
    _ = actor
    pb = resolve_slash_playbook(body.text or "", config)
    return {"playbook": pb.to_dict() if pb else None}


@router.post("/matters/{matter_id}/playbooks/{key}/run")
def start_playbook_run(
    matter_id: str,
    key: str,
    body: StartPlaybookIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """Create a planned journal run from a playbook (Approve & run in LA).

    Does not promote outputs to Libraries — human promote stays.
    """
    matter = _get_matter(db, actor, matter_id)
    _require_edit(db, actor, matter)
    body = body or StartPlaybookIn()
    pb = get_playbook(key, config)
    if pb is None:
        raise HTTPException(status_code=404, detail="playbook not found")
    try:
        run = propose_playbook_run(
            db,
            playbook=pb,
            matter_id=matter.id,
            org_id=actor.org_id,
            created_by=actor.id,
            conversation_id=body.conversation_id,
            model_name=body.model_name,
            config=config,
            title=body.title,
        )
        # Opt-in tag only — does not change playbook step graph (fail-closed default off).
        if body.workforce is True:
            run.workforce_mode = True
            if body.title:
                pass
            elif run.title and not run.title.lower().startswith("workforce"):
                run.title = f"Workforce · {run.title}"[:300]
            db.flush()
    except (JournalError, PlaybookError) as exc:
        code = int(getattr(exc, "status_code", 400) or 400)
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    audit(db, actor.id, actor.org_id, "playbook.start", "journal_run", run.id)
    db.commit()
    db.refresh(run)
    return {"run": run_out(run), "playbook": pb.to_dict()}
