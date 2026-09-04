"""Standing instructions (Memory). Injected into Assistant/orchestrate; not training."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from donna_api.models import MemoryItem

SCOPES = frozenset({"user", "matter", "org"})
_MAX_CONTENT = 4000
_MAX_TITLE = 200
_MAX_INJECT = 6000


class MemoryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def memory_out(row: MemoryItem) -> dict:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "scope": row.scope,
        "user_id": row.user_id,
        "matter_id": row.matter_id,
        "title": row.title or "",
        "content": row.content or "",
        "enabled": bool(row.enabled),
        "created_by": row.created_by or "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


def create_memory(
    db: Session,
    *,
    org_id: str,
    scope: str,
    content: str,
    actor_id: str,
    title: str = "",
    user_id: str | None = None,
    matter_id: str | None = None,
) -> MemoryItem:
    sc = (scope or "").strip().lower()
    if sc not in SCOPES:
        raise MemoryError("scope must be user, matter, or org", status_code=400)
    body = (content or "").strip()
    if not body:
        raise MemoryError("content required", status_code=400)
    if len(body) > _MAX_CONTENT:
        body = body[:_MAX_CONTENT]
    uid = user_id
    mid = matter_id
    if sc == "user":
        uid = uid or actor_id
        mid = None
        if not uid:
            raise MemoryError("user_id required for user scope", status_code=400)
    elif sc == "matter":
        if not mid:
            raise MemoryError("matter_id required for matter scope", status_code=400)
        uid = None
    else:  # org
        uid = None
        mid = None
    row = MemoryItem(
        org_id=org_id,
        scope=sc,
        user_id=uid,
        matter_id=mid,
        title=(title or "").strip()[:_MAX_TITLE],
        content=body,
        enabled=True,
        created_by=actor_id,
    )
    db.add(row)
    db.flush()
    return row


def update_memory(
    db: Session,
    row: MemoryItem,
    *,
    title: str | None = None,
    content: str | None = None,
    enabled: bool | None = None,
) -> MemoryItem:
    if title is not None:
        row.title = (title or "").strip()[:_MAX_TITLE]
    if content is not None:
        body = (content or "").strip()
        if not body:
            raise MemoryError("content required", status_code=400)
        row.content = body[:_MAX_CONTENT]
    if enabled is not None:
        row.enabled = bool(enabled)
    row.updated_at = _now()
    db.flush()
    return row


def delete_memory(db: Session, row: MemoryItem) -> None:
    db.delete(row)
    db.flush()


def list_memory(
    db: Session,
    *,
    org_id: str,
    actor_id: str,
    matter_id: str | None = None,
    scope: str | None = None,
    include_disabled: bool = False,
) -> list[MemoryItem]:
    q = db.query(MemoryItem).filter(MemoryItem.org_id == org_id)
    if not include_disabled:
        q = q.filter(MemoryItem.enabled.is_(True))
    if scope:
        sc = scope.strip().lower()
        if sc not in SCOPES:
            raise MemoryError("invalid scope filter", status_code=400)
        q = q.filter(MemoryItem.scope == sc)
    rows = q.order_by(MemoryItem.created_at.desc()).limit(200).all()
    out: list[MemoryItem] = []
    for r in rows:
        if r.scope == "org":
            out.append(r)
        elif r.scope == "user" and r.user_id == actor_id:
            out.append(r)
        elif r.scope == "matter" and matter_id and r.matter_id == matter_id:
            out.append(r)
        elif r.scope == "matter" and not matter_id and scope == "matter":
            out.append(r)
    return out


def active_memory_for_run(
    db: Session,
    *,
    org_id: str,
    actor_id: str,
    matter_id: str | None,
) -> list[MemoryItem]:
    """Org + this matter + this user, enabled only."""
    rows = (
        db.query(MemoryItem)
        .filter(MemoryItem.org_id == org_id, MemoryItem.enabled.is_(True))
        .order_by(MemoryItem.created_at.asc())
        .all()
    )
    out: list[MemoryItem] = []
    for r in rows:
        if r.scope == "org":
            out.append(r)
        elif r.scope == "matter" and matter_id and r.matter_id == matter_id:
            out.append(r)
        elif r.scope == "user" and r.user_id == actor_id:
            out.append(r)
    return out


def format_memory_block(items: list[MemoryItem]) -> str:
    if not items:
        return ""
    lines = ["Standing instructions (Memory):"]
    budget = _MAX_INJECT
    for r in items:
        title = (r.title or "").strip()
        label = f"[{r.scope}]" + (f" {title}" if title else "")
        body = (r.content or "").strip()
        chunk = f"{label}: {body}"
        if len(chunk) > budget:
            chunk = chunk[: max(0, budget - 1)].rstrip() + "…"
        lines.append(chunk)
        budget -= len(chunk) + 1
        if budget <= 0:
            break
    return "\n".join(lines)


def memory_system_suffix(
    db: Session,
    *,
    org_id: str,
    actor_id: str,
    matter_id: str | None,
) -> str:
    items = active_memory_for_run(db, org_id=org_id, actor_id=actor_id, matter_id=matter_id)
    return format_memory_block(items)
