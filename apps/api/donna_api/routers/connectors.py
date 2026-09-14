"""Admin connector catalog. Default Off; Admin may enable gated kinds with an endpoint."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.db import get_db
from donna_api.deps import Actor, require_role
from donna_api.models import Connector
from donna_connectors.policy import (
    CATALOG,
    ConnectorDenied,
    assert_enable_allowed,
    catalog,
    endpoint_from_config,
    is_admin_gated_kind,
    parse_config,
)

router = APIRouter(prefix="/admin/connectors", tags=["connectors"])


class ConnectorUpdateIn(BaseModel):
    enabled: bool | None = None
    config: dict | None = None
    endpoint: str | None = None
    name: str | None = None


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
    return db.query(Connector).filter(Connector.org_id == org_id).all()


def _row_out(row: Connector, *, base: dict | None = None) -> dict:
    endpoint = endpoint_from_config(row.config_json)
    item = dict(base or {})
    item.update(
        {
            "id": row.id,
            "kind": row.kind,
            "name": row.name,
            "enabled": bool(row.enabled) and bool(endpoint),
            "enable_allowed": is_admin_gated_kind(row.kind),
            "needs_endpoint": True,
            "endpoint": endpoint,
            "config": parse_config(row.config_json),
            "reason": item.get("reason")
            or (
                "Off until Admin sets an endpoint and enables."
                if not endpoint
                else ("On." if row.enabled else "Configured; toggle On to enable.")
            ),
        }
    )
    return item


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
        if row is None:
            items.append({**item, "id": "", "endpoint": "", "config": {}})
            continue
        items.append(_row_out(row, base=item))
    return {"connectors": items, "enable_allowed": True}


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
        assert_enable_allowed(row.kind, config_json=row.config_json)
    except ConnectorDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    row.enabled = True
    db.commit()
    db.refresh(row)
    return {"connector": _row_out(row)}


@router.post("/{connector_id}/disable")
def disable_connector(
    connector_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.get(Connector, connector_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="connector not found")
    row.enabled = False
    db.commit()
    db.refresh(row)
    return {"connector": _row_out(row)}


@router.put("/{connector_id}")
def update_connector(
    connector_id: str,
    body: ConnectorUpdateIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.get(Connector, connector_id)
    if row is None or row.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="connector not found")
    if not is_admin_gated_kind(row.kind):
        raise HTTPException(status_code=403, detail="unknown connector kind")
    cfg = parse_config(row.config_json)
    if body.config is not None:
        if not isinstance(body.config, dict):
            raise HTTPException(status_code=400, detail="config must be an object")
        cfg.update({str(k): v for k, v in body.config.items()})
    if body.endpoint is not None:
        endpoint = (body.endpoint or "").strip()
        if endpoint:
            cfg["endpoint"] = endpoint
        else:
            cfg.pop("endpoint", None)
            cfg.pop("base_url", None)
            cfg.pop("url", None)
    row.config_json = json.dumps(cfg)
    if body.name is not None and body.name.strip():
        row.name = body.name.strip()
    if body.enabled is not None:
        if body.enabled:
            try:
                assert_enable_allowed(row.kind, config_json=row.config_json)
            except ConnectorDenied as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            row.enabled = True
        else:
            row.enabled = False
    db.commit()
    db.refresh(row)
    return {"connector": _row_out(row)}
