"""Memory API — standing instructions (user / matter / org). Not training."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor
from donna_api.memory_items import (
    MemoryError,
    create_memory,
    delete_memory,
    list_memory,
    memory_out,
    update_memory,
)
from donna_api.memory_model import MemoryItem
from donna_api.routers.matters import _get_matter
from donna_api.security import has_at_least

router = APIRouter(tags=["memory"])


class MemoryCreateIn(BaseModel):
    scope: str = "user"
    title: str = ""
    content: str = ""
    matter_id: str | None = None
    enabled: bool = True


class MemoryUpdateIn(BaseModel):
    title: str | None = None
    content: str | None = None
    enabled: bool | None = None


def _raise(exc: MemoryError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _can_write_org(actor: Actor) -> bool:
    return bool(has_at_least(actor.roles, "app_admin") or has_at_least(actor.roles, "lawyer"))


@router.get("/memory")
def list_memory_items(
    matter_id: str | None = None,
    scope: str | None = None,
    include_disabled: bool = False,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    if matter_id:
        _get_matter(db, actor, matter_id)
    try:
        rows = list_memory(
            db,
            org_id=actor.org_id,
            actor_id=actor.id,
            matter_id=matter_id,
            scope=scope,
            include_disabled=include_disabled,
        )
    except MemoryError as exc:
        _raise(exc)
        return {"items": []}
    return {"items": [memory_out(r) for r in rows]}


@router.post("/memory")
def create_memory_item(
    body: MemoryCreateIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="viewers cannot write memory")
    scope = (body.scope or "user").strip().lower()
    if scope == "org" and not _can_write_org(actor):
        raise HTTPException(status_code=403, detail="lawyer+ required for org memory")
    if scope == "matter":
        if not body.matter_id:
            raise HTTPException(status_code=400, detail="matter_id required for matter scope")
        _get_matter(db, actor, body.matter_id)
    try:
        row = create_memory(
            db,
            org_id=actor.org_id,
            scope=scope,
            content=body.content,
            actor_id=actor.id,
            title=body.title,
            matter_id=body.matter_id,
            user_id=actor.id if scope == "user" else None,
        )
        if body.enabled is False:
            row = update_memory(db, row, enabled=False)
    except MemoryError as exc:
        _raise(exc)
        raise
    audit(db, actor.id, actor.org_id, "memory.create", "memory_item", row.id)
    db.commit()
    db.refresh(row)
    return memory_out(row)


@router.patch("/memory/{item_id}")
def patch_memory_item(
    item_id: str,
    body: MemoryUpdateIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row = db.get(MemoryItem, item_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="memory not found")
    if row.scope == "user" and row.user_id != actor.id and not has_at_least(actor.roles, "app_admin"):
        raise HTTPException(status_code=403, detail="cannot edit another user's memory")
    if row.scope == "org" and not _can_write_org(actor):
        raise HTTPException(status_code=403, detail="lawyer+ required for org memory")
    if row.scope == "matter" and row.matter_id:
        _get_matter(db, actor, row.matter_id)
    try:
        row = update_memory(
            db,
            row,
            title=body.title,
            content=body.content,
            enabled=body.enabled,
        )
    except MemoryError as exc:
        _raise(exc)
        raise
    audit(db, actor.id, actor.org_id, "memory.update", "memory_item", row.id)
    db.commit()
    db.refresh(row)
    return memory_out(row)


@router.delete("/memory/{item_id}")
def delete_memory_item(
    item_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row = db.get(MemoryItem, item_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="memory not found")
    if row.scope == "user" and row.user_id != actor.id and not has_at_least(actor.roles, "app_admin"):
        raise HTTPException(status_code=403, detail="cannot delete another user's memory")
    if row.scope == "org" and not _can_write_org(actor):
        raise HTTPException(status_code=403, detail="lawyer+ required for org memory")
    if row.scope == "matter" and row.matter_id:
        _get_matter(db, actor, row.matter_id)
    mid = row.id
    delete_memory(db, row)
    audit(db, actor.id, actor.org_id, "memory.delete", "memory_item", mid)
    db.commit()
    return {"ok": True, "id": mid}
