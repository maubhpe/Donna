from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deletes import purge_matter, remove_matter_objects
from donna_api.deps import Actor, get_actor
from donna_api.journal import list_runs
from donna_api.models import (
    Conversation,
    File,
    GroupMember,
    Matter,
    MatterGroupShare,
    MatterUserShare,
    Output,
    ReviewRow,
    ReviewTable,
)

router = APIRouter(prefix="/matters", tags=["matters"])


class MatterIn(BaseModel):
    title: str
    client_name: str = ""
    description: str = ""


class ShareIn(BaseModel):
    user_ids: list[str] = Field(default_factory=list)
    group_ids: list[str] = Field(default_factory=list)
    permission: str = "edit"


def _visible_ids(db: Session, actor: Actor) -> set[str]:
    if actor.has("app_admin"):
        return {m.id for m in db.query(Matter).filter(Matter.org_id == actor.org_id)}
    owned = {m.id for m in db.query(Matter).filter(Matter.owner_id == actor.id)}
    user_shares = {s.matter_id for s in db.query(MatterUserShare).filter(MatterUserShare.user_id == actor.id)}
    group_ids = [g.group_id for g in db.query(GroupMember).filter(GroupMember.user_id == actor.id)]
    group_shares = set()
    if group_ids:
        group_shares = {s.matter_id for s in db.query(MatterGroupShare).filter(MatterGroupShare.group_id.in_(group_ids))}
    return owned | user_shares | group_shares


def _get_matter(db: Session, actor: Actor, matter_id: str) -> Matter:
    m = db.get(Matter, matter_id)
    if m is None or m.id not in _visible_ids(db, actor):
        raise HTTPException(status_code=404, detail="matter not found")
    return m


def _can_edit(db: Session, actor: Actor, matter: Matter) -> bool:
    if actor.has("app_admin") or matter.owner_id == actor.id:
        return True
    if not actor.has("reviewer"):
        return False
    share = db.get(MatterUserShare, (matter.id, actor.id))
    if share and share.permission in {"edit", "admin"}:
        return True
    return actor.has("lawyer")


@router.get("")
def list_matters(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    ids = _visible_ids(db, actor)
    rows = db.query(Matter).filter(Matter.id.in_(ids)).all() if ids else []
    return {
        "matters": [
            {
                "id": m.id,
                "title": m.title,
                "client_name": m.client_name,
                "description": m.description or "",
                "status": m.status,
                "owner_id": m.owner_id,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ]
    }


@router.post("")
def create_matter(
    body: MatterIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    if not actor.has("lawyer"):
        raise HTTPException(status_code=403, detail="lawyers and above can create matters")
    m = Matter(
        org_id=actor.org_id,
        title=body.title,
        client_name=body.client_name,
        description=body.description,
        owner_id=actor.id,
    )
    db.add(m)
    db.flush()
    audit(db, actor.id, actor.org_id, "matter.create", "matter", m.id)
    db.commit()
    return {"matter": {"id": m.id, "title": m.title}}


@router.get("/{matter_id}")
def get_matter(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    m = _get_matter(db, actor, matter_id)
    files = db.query(File).filter(File.matter_id == m.id, File.deleted_at.is_(None)).all()
    convos = db.query(Conversation).filter(Conversation.matter_id == m.id).all()
    runs = list_runs(db, m.id)
    outputs = db.query(Output).filter(Output.matter_id == m.id).all()
    tables = db.query(ReviewTable).filter(ReviewTable.matter_id == m.id).all()
    review = []
    for t in tables:
        review.extend(db.query(ReviewRow).filter(ReviewRow.table_id == t.id).all())
    users = db.query(MatterUserShare).filter(MatterUserShare.matter_id == m.id).all()
    groups = db.query(MatterGroupShare).filter(MatterGroupShare.matter_id == m.id).all()
    return {
        "matter": {
            "id": m.id,
            "title": m.title,
            "client_name": m.client_name,
            "description": m.description,
            "status": m.status,
            "owner_id": m.owner_id,
        },
        "files": [
            {"id": f.id, "filename": f.filename, "byte_size": f.byte_size, "mime": f.mime, "ingested": bool(f.ingested_at)}
            for f in files
        ],
        "conversations": [{"id": c.id, "title": c.title, "model_name": c.model_name} for c in convos],
        "runs": [
            {
                "id": r.id,
                "title": r.title or "",
                "playbook_key": r.playbook_key,
                "status": r.status,
            }
            for r in runs
        ],
        "outputs": [{"id": o.id, "filename": o.filename, "mime": o.mime, "byte_size": o.byte_size, "text_body": o.text_body} for o in outputs],
        "review": [{"id": r.id, "field_key": r.field_key, "field_value": r.field_value, "locator": r.locator} for r in review],
        "review_tables": [
            {
                "id": t.id,
                "name": t.name,
                "schema_json": t.schema_json,
            }
            for t in tables
        ],
        "members": {
            "users": [{"user_id": s.user_id, "permission": s.permission} for s in users],
            "groups": [{"group_id": s.group_id, "permission": s.permission} for s in groups],
            "owner_id": m.owner_id,
        },
    }


@router.patch("/{matter_id}")
def update_matter(
    matter_id: str,
    body: MatterIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    m = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, m):
        raise HTTPException(status_code=403, detail="cannot edit this matter")
    m.title = body.title
    m.client_name = body.client_name
    m.description = body.description
    m.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"matter": {"id": m.id, "title": m.title}}


@router.delete("/{matter_id}")
def delete_matter(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    m = _get_matter(db, actor, matter_id)
    if not (actor.has("app_admin") or m.owner_id == actor.id):
        raise HTTPException(status_code=403, detail="only owner or app_admin can delete")
    keys = purge_matter(db, m)
    db.commit()
    remove_matter_objects(db, actor.org_id, keys)
    return {"ok": True}


@router.post("/{matter_id}/share")
def share_matter(
    matter_id: str,
    body: ShareIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    m = _get_matter(db, actor, matter_id)
    if not (actor.has("matter_admin") or m.owner_id == actor.id):
        raise HTTPException(status_code=403, detail="cannot share this matter")
    for uid in body.user_ids:
        existing = db.get(MatterUserShare, (m.id, uid))
        if existing:
            existing.permission = body.permission
        else:
            db.add(MatterUserShare(matter_id=m.id, user_id=uid, permission=body.permission))
    for gid in body.group_ids:
        existing = db.get(MatterGroupShare, (m.id, gid))
        if existing:
            existing.permission = body.permission
        else:
            db.add(MatterGroupShare(matter_id=m.id, group_id=gid, permission=body.permission))
    audit(db, actor.id, actor.org_id, "matter.share", "matter", m.id)
    db.commit()
    return {"ok": True}
