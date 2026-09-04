"""Libraries + governed promote-to-library API (cw-5).

Human-gated only. Local-only; no vault upload; no cloud DMS.
Phase 6: Approve chunks+indexes firm Libraries RAG (Library on retrieves it).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.promote import (
    PromoteError,
    approve_promote,
    can_approve_promote,
    cancel_promote,
    collection_out,
    ensure_default_collections,
    get_proposal,
    item_out,
    list_library_items,
    list_proposals,
    proposal_out,
    propose_promote,
    reject_promote,
)
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["libraries"])


class ProposeIn(BaseModel):
    title: str
    collection_key: str = "precedents"
    source_kind: str = "knowledge"  # file | knowledge | output
    source_file_id: str | None = None
    source_output_id: str | None = None
    journal_run_id: str | None = None
    scrub_preview: str = ""


class ReviewIn(BaseModel):
    review_note: str = ""


class CancelIn(BaseModel):
    reason: str = ""


def _raise(exc: PromoteError) -> None:
    raise HTTPException(status_code=int(exc.status_code or 400), detail=str(exc)) from exc


def _require_propose(db: Session, actor: Actor, matter) -> None:
    if not actor.has("lawyer"):
        raise HTTPException(status_code=403, detail="lawyers and above can propose promote")
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot propose promote on this matter")


def _require_proposal(db: Session, actor: Actor, proposal_id: str):
    row = get_proposal(db, proposal_id)
    if row is None or (row.org_id and row.org_id != actor.org_id and not actor.has("app_admin")):
        raise HTTPException(status_code=404, detail="proposal not found")
    matter = _get_matter(db, actor, row.matter_id)
    return row, matter


@router.get("/libraries/collections")
def list_collections(
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    rows = ensure_default_collections(db, actor.org_id)
    db.commit()
    return {"collections": [collection_out(c) for c in rows]}


@router.get("/libraries/items")
def list_items(
    collection_key: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    rows = list_library_items(db, org_id=actor.org_id, collection_key=collection_key)
    db.commit()  # persist ensure_default_collections if first visit
    return {
        "items": [item_out(item, coll) for item, coll in rows],
        # Phase 6: rag_indexed True after Approve index; Assistant Library on retrieves.
        "firm_rag": "indexed-on-approve",
    }


@router.get("/libraries/proposals")
def list_org_proposals(
    matter_id: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Audit/journal of promote proposals (ids/status + scrub preview). No secrets."""
    matter = None
    if matter_id:
        matter = _get_matter(db, actor, matter_id)
    elif not actor.has("app_admin"):
        raise HTTPException(status_code=400, detail="matter_id required")
    try:
        rows = list_proposals(db, org_id=actor.org_id, matter_id=matter_id, status=status)
    except PromoteError as exc:
        _raise(exc)
    out = []
    for r in rows:
        if matter is not None:
            can = can_approve_promote(actor.roles, actor.id, matter)
        else:
            # app_admin org-wide list
            can = True
        out.append(proposal_out(r, can_approve=can))
    return {"proposals": out}


@router.post("/matters/{matter_id}/promote")
def propose_matter_promote(
    matter_id: str,
    body: ProposeIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """T1: Explicit Propose promote from matter context. Does not land in Libraries."""
    matter = _get_matter(db, actor, matter_id)
    _require_propose(db, actor, matter)
    try:
        row = propose_promote(
            db,
            matter=matter,
            org_id=actor.org_id,
            proposed_by=actor.id,
            title=body.title,
            collection_key=body.collection_key,
            source_kind=body.source_kind,
            source_file_id=body.source_file_id,
            source_output_id=body.source_output_id,
            journal_run_id=body.journal_run_id,
            scrub_preview=body.scrub_preview,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(
        db,
        actor.id,
        actor.org_id,
        "promote.propose",
        "promote_proposal",
        row.id,
        detail=f"status={row.status};collection={row.collection_key}",
    )
    db.commit()
    db.refresh(row)
    return {
        "proposal": proposal_out(
            row, can_approve=can_approve_promote(actor.roles, actor.id, matter)
        )
    }


@router.get("/promote/{proposal_id}")
def get_promote_proposal(
    proposal_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    return {
        "proposal": proposal_out(
            row, can_approve=can_approve_promote(actor.roles, actor.id, matter)
        )
    }


@router.post("/promote/{proposal_id}/approve")
def approve_promote_proposal(
    proposal_id: str,
    body: ReviewIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """Human Approve & publish — lands in Libraries and indexes RAG (Phase 6)."""
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or ReviewIn()
    try:
        row = approve_promote(
            db,
            row,
            matter=matter,
            actor_id=actor.id,
            actor_roles=actor.roles,
            review_note=body.review_note,
            config=config,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(
        db,
        actor.id,
        actor.org_id,
        "promote.approve",
        "promote_proposal",
        row.id,
        detail=f"library_item_id={row.library_item_id or ''}",
    )
    db.commit()
    db.refresh(row)
    return {
        "proposal": proposal_out(
            row, can_approve=False
        )
    }


@router.post("/promote/{proposal_id}/reject")
def reject_promote_proposal(
    proposal_id: str,
    body: ReviewIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or ReviewIn()
    try:
        row = reject_promote(
            db,
            row,
            matter=matter,
            actor_id=actor.id,
            actor_roles=actor.roles,
            review_note=body.review_note,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "promote.reject", "promote_proposal", row.id)
    db.commit()
    db.refresh(row)
    return {"proposal": proposal_out(row, can_approve=False)}


@router.post("/promote/{proposal_id}/cancel")
def cancel_promote_proposal(
    proposal_id: str,
    body: CancelIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or CancelIn()
    gate = can_approve_promote(actor.roles, actor.id, matter)
    if row.proposed_by != actor.id and not gate:
        raise HTTPException(status_code=403, detail="cannot cancel this proposal")
    try:
        row = cancel_promote(
            db,
            row,
            actor_id=actor.id,
            reason=body.reason,
            allow=gate and row.proposed_by != actor.id,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "promote.cancel", "promote_proposal", row.id)
    db.commit()
    db.refresh(row)
    return {"proposal": proposal_out(row, can_approve=False)}
