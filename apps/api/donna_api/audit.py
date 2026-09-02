from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import AuditEvent


def audit(db: Session, actor_id: str, org_id: str, action: str, entity: str = "", entity_id: str = "", detail: str = "") -> None:
    db.add(
        AuditEvent(
            actor_id=actor_id,
            org_id=org_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            detail=detail[:400],
        )
    )
