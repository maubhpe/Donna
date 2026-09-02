"""Admin connector catalog. Every listed kind stays off; enable is refused."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from donna_api.db import get_db
from donna_api.deps import Actor, require_role
from donna_api.models import Connector
from donna_connectors.policy import (
    CATALOG,
    ConnectorDenied,
    assert_enable_refused,
    catalog,
    is_disabled_kind,
)

router = APIRouter(prefix="/admin/connectors", tags=["connectors"])


def _ensure_rows(db: Session, org_id: str) -> list[Connector]:
    have = {c.kind for c in db.query(Connector).filter(Connector.org_id == org_id)}
    for item in CATALOG:
        if item["kind"] not in have:
            db.add(
                Connector(
                    org_id=org_id,
                    kind=item["kind"],
                    name=item["name"],
                    enabled=False,
                    config_json="{}",
                )
            )
    db.flush()
    rows = db.query(Connector).filter(Connector.org_id == org_id).all()
    for row in rows:
        if is_disabled_kind(row.kind) and row.enabled:
            row.enabled = False
    return rows


@router.get("")
def list_connectors(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    rows = _ensure_rows(db, actor.org_id)
    db.commit()
    by_kind = {r.kind: r for r in rows}
    items = []
    for item in catalog():
        row = by_kind.get(item["kind"])
        items.append(
            {
                **item,
                "id": row.id if row else "",
                "enabled": False,
                "enable_allowed": False,
            }
        )
    return {"connectors": items, "enable_allowed": False}


@router.post("/{connector_id}/enable")
def enable_connector(
    connector_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.get(Connector, connector_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="connector not found")
    try:
        assert_enable_refused(row.kind)
    except ConnectorDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    raise HTTPException(status_code=403, detail="connector enable refused")


@router.put("/{connector_id}")
def update_connector(
    connector_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.get(Connector, connector_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="connector not found")
    try:
        assert_enable_refused(row.kind)
    except ConnectorDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    raise HTTPException(status_code=403, detail="connector update refused")
