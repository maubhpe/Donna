from __future__ import annotations

from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, require_role, settings_dep
from donna_api.debug_runs import LA_FUNCTIONS, get_debug_run, list_debug_runs
from donna_api.models import (
    AuditEvent,
    Group,
    ObjectStoreConfig,
    Provider,
    ProviderModel,
    Role,
    RoleModelEnable,
    SystemSetting,
    User,
    VectorStoreConfig,
)
from donna_api.role_models import ModelsError, apply_embed_choice, apply_patch, list_models_admin
from donna_api.usage import (
    usage_active_users,
    usage_by_business_unit,
    usage_by_group,
    usage_by_matter,
    usage_by_model,
    usage_by_user,
    usage_export_csv,
    usage_files_per_matter,
    usage_matter_overview,
    usage_summary,
)
from donna_api.policy import assert_discover_destination, overlay_live_settings
from donna_api.retrieval import get_vector_driver
from donna_api.s3store import StoreTarget, connectivity_test, target_from_row
from donna_api.security import decrypt_secret, encrypt_secret, ROLES
from donna_shared.egress import EgressDenied, assert_allowed, rewrite_loopback_url

router = APIRouter(prefix="/admin", tags=["admin"])


class ProviderIn(BaseModel):
    name: str
    kind: str = "openai_compatible"
    base_url: str = ""
    api_key: str = ""
    enabled: bool = True
    # Chat/embed model ids are not required. Assignment happens later (Models).
    # Optional leftover: mark one discovered name kind=embed if a client still sends it.
    embed_model: str = ""



def _prior_embed_names(db: Session, provider_id: str) -> set[str]:
    """Names currently marked kind=embed for this provider."""
    return {
        m.name
        for m in db.query(ProviderModel)
        .filter(ProviderModel.provider_id == provider_id, ProviderModel.kind == "embed")
        .all()
    }


def replace_provider_models(
    db: Session,
    provider_id: str,
    names: list[str],
    *,
    embed_model: str = "",
    preserve_embeds: set[str] | None = None,
) -> None:
    """Replace ProviderModel rows after discover.

    Chosen embed (or previously marked embeds still present) get kind=embed;
    all other discovered names stay kind=chat so assistant bind / chat pickers
    keep working.
    """
    chosen = (embed_model or "").strip()
    preserve = preserve_embeds or set()
    db.query(ProviderModel).filter(ProviderModel.provider_id == provider_id).delete()
    seen: set[str] = set()
    for name in names:
        if not name:
            continue
        if chosen:
            kind = "embed" if name == chosen else "chat"
        else:
            kind = "embed" if name in preserve else "chat"
        db.add(ProviderModel(provider_id=provider_id, name=name, kind=kind))
        seen.add(name)
    # Discover sometimes omits the sticky embed name — keep it as kind=embed.
    if chosen and chosen not in seen:
        db.add(ProviderModel(provider_id=provider_id, name=chosen, kind="embed"))


class S3In(BaseModel):
    name: str = "default"
    endpoint: str = ""
    region: str = "us-east-1"
    bucket: str = ""
    access_key: str = ""
    secret_key: str = ""
    secure: bool = False
    prefix: str = "vault"


class VectorIn(BaseModel):
    name: str = "default"
    driver: str = "qdrant"
    url: str = ""
    collection: str = "donna_chunks"
    api_key: str = ""


@router.get("/providers")
def list_providers(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    rows = db.query(Provider).filter(Provider.org_id == actor.org_id).all()
    return {
        "providers": [
            {
                "id": p.id,
                "name": p.name,
                "kind": p.kind,
                "base_url": p.base_url,
                "enabled": p.enabled,
                "has_key": bool(p.api_key_enc),
                "models": [{"id": m.id, "name": m.name, "kind": m.kind} for m in p.models],
            }
            for p in rows
        ]
    }


@router.post("/providers")
def create_provider(
    body: ProviderIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    p = Provider(
        org_id=actor.org_id,
        name=name,
        kind=body.kind,
        base_url=body.base_url,
        api_key_enc=encrypt_secret(body.api_key, config),
        enabled=body.enabled,
    )
    db.add(p)
    audit(db, actor.id, actor.org_id, "provider.create", "provider")
    db.commit()
    db.refresh(p)
    if (body.embed_model or "").strip():
        apply_embed_choice(db, p.id, body.embed_model)
        db.commit()
    return {"provider": {"id": p.id, "name": p.name, "base_url": p.base_url}}


@router.patch("/providers/{provider_id}")
def update_provider(
    provider_id: str,
    body: ProviderIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    p = db.get(Provider, provider_id)
    if p is None or p.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="provider not found")
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    p.name = name
    p.kind = body.kind
    p.base_url = body.base_url
    p.enabled = body.enabled
    if body.api_key:
        p.api_key_enc = encrypt_secret(body.api_key, config)
    if (body.embed_model or "").strip():
        apply_embed_choice(db, p.id, body.embed_model)
    db.commit()
    return {"ok": True}


@router.delete("/providers/{provider_id}")
def delete_provider(
    provider_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    p = db.get(Provider, provider_id)
    if p is None or p.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="provider not found")
    db.query(RoleModelEnable).filter(RoleModelEnable.provider_id == provider_id).delete()
    db.delete(p)
    db.commit()
    return {"ok": True}



def _discover_models(base_url: str, api_key: str, live: dict) -> list[str]:
    """List models from an Admin-gated OpenAI-compatible (or Ollama tags) endpoint."""
    import httpx

    base = rewrite_loopback_url(base_url).rstrip("/")
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    models: list[str] = []
    last_error = ""
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        for path in ("/models", "/v1/models", "/api/tags"):
            try:
                r = client.get(base + path, headers=headers)
                if r.status_code in (301, 302, 303, 307, 308):
                    loc = (r.headers.get("location") or "").strip()
                    if loc:
                        try:
                            assert_discover_destination(str(r.url.join(loc)), live)
                        except EgressDenied as exc:
                            raise HTTPException(status_code=403, detail="discover redirect denied") from exc
                    raise HTTPException(status_code=403, detail="discover redirect denied")
                if r.status_code >= 400:
                    last_error = f"{path} -> {r.status_code}"
                    continue
                data = r.json()
                if isinstance(data, dict) and "data" in data:
                    models = [str(m.get("id") or m.get("name")) for m in data.get("data") or [] if isinstance(m, dict)]
                elif isinstance(data, dict) and "models" in data:
                    models = [str(m.get("name") or m.get("model") or m) for m in data.get("models") or []]
                break
            except HTTPException:
                raise
            except Exception as exc:
                last_error = str(exc)
    if not models and last_error:
        raise HTTPException(status_code=502, detail=f"discover failed: {last_error}")
    return [m for m in models if m]


class ProviderTestIn(BaseModel):
    base_url: str = ""
    api_key: str = ""


@router.post("/providers/test")
def test_provider(
    body: ProviderTestIn,
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
    db: Session = Depends(get_db),
) -> dict:
    """Probe a URL without saving. Destination must pass egress. Does not persist models or the key."""
    if not (body.base_url or "").strip():
        raise HTTPException(status_code=400, detail="no provider configured")
    live = overlay_live_settings(config, db)
    dest = rewrite_loopback_url(body.base_url.strip())
    try:
        assert_discover_destination(dest, live)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    models = _discover_models(dest, body.api_key or "", live)
    return {"models": models, "base_url": body.base_url.strip()}

@router.get("/providers/{provider_id}/discover")
def discover(
    provider_id: str,
    embed_model: str | None = Query(None),
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    """Discover models from a configured provider. Destination must pass egress.

    Optional embed_model marks that name kind=embed; otherwise prior embed kinds
    for names still returned are preserved (discover must not wipe the choice).
    """
    p = db.get(Provider, provider_id)
    if p is None or p.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="provider not found")
    if not p.base_url:
        raise HTTPException(status_code=400, detail="no provider configured")
    live = overlay_live_settings(config, db)
    dest = rewrite_loopback_url(p.base_url)
    try:
        assert_discover_destination(dest, live)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    # Discover only after the inference endpoint gate (empty refused; public IP:port OK).
    key = decrypt_secret(p.api_key_enc, config)
    models = _discover_models(dest, key, live)
    prior_embeds = _prior_embed_names(db, p.id)
    replace_provider_models(
        db,
        p.id,
        models,
        embed_model=embed_model or "",
        preserve_embeds=prior_embeds,
    )
    audit(db, actor.id, actor.org_id, "provider.discover", "provider", p.id)
    db.commit()
    return {"models": models, "base_url": p.base_url}


class ModelsPatchIn(BaseModel):
    role: str
    provider_id: str
    provider_enabled: bool | None = None
    model_name: str | None = None
    model_enabled: bool | None = None
    set_all: bool | None = None
    set_none: bool | None = None


@router.get("/models")
def admin_list_models(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    """AM2/AM4: providers + per-role model enables. Configured providers always enabled; models none-on by default."""
    return list_models_admin(db, actor.org_id)


@router.patch("/models")
def admin_patch_models(
    body: ModelsPatchIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    """Auto-save a role/provider/model enable. Worker and embedder stay single-select."""
    try:
        snapshot = apply_patch(
            db,
            actor.org_id,
            role=body.role,
            provider_id=body.provider_id,
            provider_enabled=body.provider_enabled,
            model_name=body.model_name,
            model_enabled=body.model_enabled,
            set_all=body.set_all,
            set_none=body.set_none,
        )
    except ModelsError as exc:
        detail = str(exc)
        code = 404 if "not found" in detail else 400
        raise HTTPException(status_code=code, detail=detail) from exc
    audit(db, actor.id, actor.org_id, "models.assign", "provider", body.provider_id)
    db.commit()
    return snapshot


@router.get("/s3")
def get_s3(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.query(ObjectStoreConfig).filter(ObjectStoreConfig.org_id == actor.org_id).first()
    if row is None:
        return {"s3": None}
    return {
        "s3": {
            "id": row.id,
            "name": row.name,
            "endpoint": row.endpoint,
            "region": row.region,
            "bucket": row.bucket,
            "secure": row.secure,
            "prefix": row.prefix,
            "has_keys": bool(row.access_key_enc),
        }
    }


@router.put("/s3")
def put_s3(
    body: S3In,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    if not (body.endpoint or "").strip():
        raise HTTPException(status_code=400, detail="endpoint is required")
    row = db.query(ObjectStoreConfig).filter(ObjectStoreConfig.org_id == actor.org_id).first()
    if row is None:
        row = ObjectStoreConfig(org_id=actor.org_id)
        db.add(row)
    row.name = body.name
    row.endpoint = body.endpoint
    row.region = body.region
    row.bucket = body.bucket
    row.secure = body.secure
    row.prefix = body.prefix
    if body.access_key:
        row.access_key_enc = encrypt_secret(body.access_key, config)
    if body.secret_key:
        row.secret_key_enc = encrypt_secret(body.secret_key, config)
    db.commit()
    return {"ok": True}


@router.post("/s3/test")
def test_s3(
    body: S3In | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    live = overlay_live_settings(config, db)
    endpoint = ((body.endpoint if body else "") or "").strip()
    if endpoint:
        dest = rewrite_loopback_url(endpoint)
        try:
            assert_allowed(dest, live)
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        target = StoreTarget(
            endpoint=dest,
            region=body.region,
            bucket=body.bucket,
            access_key=body.access_key or "",
            secret_key=body.secret_key or "",
            secure=body.secure,
            prefix=body.prefix,
        )
        return connectivity_test(target, live)
    row = db.query(ObjectStoreConfig).filter(ObjectStoreConfig.org_id == actor.org_id).first()
    if row is None or not (row.endpoint or "").strip():
        raise HTTPException(status_code=400, detail="endpoint is required")
    dest = rewrite_loopback_url(row.endpoint.strip())
    try:
        assert_allowed(dest, live)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    target = target_from_row(row, live)
    target.endpoint = dest
    return connectivity_test(target, live)


@router.get("/vector")
def get_vector(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = db.query(VectorStoreConfig).filter(VectorStoreConfig.org_id == actor.org_id).first()
    if row is None:
        return {"vector": None}
    return {
        "vector": {
            "id": row.id,
            "name": row.name,
            "driver": row.driver,
            "url": row.url,
            "collection": row.collection,
            "has_key": bool(row.api_key_enc),
        }
    }


@router.put("/vector")
def put_vector(
    body: VectorIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    if body.driver != "qdrant":
        raise HTTPException(status_code=400, detail="driver must be qdrant")
    if not (body.url or "").strip():
        raise HTTPException(status_code=400, detail="url is required")
    row = db.query(VectorStoreConfig).filter(VectorStoreConfig.org_id == actor.org_id).first()
    if row is None:
        row = VectorStoreConfig(org_id=actor.org_id)
        db.add(row)
    row.name = body.name
    row.driver = body.driver
    row.url = body.url
    row.collection = body.collection
    if body.api_key:
        row.api_key_enc = encrypt_secret(body.api_key, config)
    db.commit()
    return {"ok": True}


@router.post("/vector/test")
def test_vector(
    body: VectorIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    live = overlay_live_settings(config, db)
    url = ((body.url if body else "") or "").strip()
    if url:
        driver_name = (body.driver if body else "qdrant") or "qdrant"
        if driver_name != "qdrant":
            raise HTTPException(status_code=400, detail="driver must be qdrant")
        dest = rewrite_loopback_url(url)
        try:
            assert_allowed(dest, live)
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        key = (body.api_key if body else "") or ""
        draft = SimpleNamespace(
            id="",
            org_id=actor.org_id,
            name=(body.name if body else "") or "default",
            driver="qdrant",
            url=dest,
            collection=(body.collection if body else "") or "donna_chunks",
            api_key_enc=encrypt_secret(key, config) if key else "",
            is_active=True,
        )
        driver = get_vector_driver(draft, config)
        return driver.ping()
    row = db.query(VectorStoreConfig).filter(VectorStoreConfig.org_id == actor.org_id).first()
    if row is None or not (row.url or "").strip():
        raise HTTPException(status_code=400, detail="vector is not configured")
    if row.driver != "qdrant":
        raise HTTPException(status_code=400, detail="driver must be qdrant")
    dest = rewrite_loopback_url(row.url.strip())
    try:
        assert_allowed(dest, live)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    driver = get_vector_driver(
        SimpleNamespace(
            id=row.id,
            org_id=row.org_id,
            name=row.name,
            driver="qdrant",
            url=dest,
            collection=row.collection,
            api_key_enc=row.api_key_enc,
            is_active=True,
        ),
        config,
    )
    return driver.ping()


class EgressIn(BaseModel):
    allowlist: list[str] | None = None
    allow_public_endpoints: bool | None = None
    network_mode: str | None = None


class SettingsIn(BaseModel):
    values: dict[str, str] = {}


@router.get("/settings")
def get_settings_admin(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    live = overlay_live_settings(config, db)
    rows = {s.key: s.value for s in db.query(SystemSetting).all()}
    egress = live.get("egress") or {}
    inf = live.get("inference") or {}
    return {
        "allow_public_endpoints": bool(egress.get("allow_public_endpoints")),
        "allowlist": egress.get("allowlist") or [],
        "network_mode": egress.get("network_mode") or "private",
        "inference_configured": bool(str(inf.get("base_url") or "").strip()),
        "db": rows,
    }


@router.put("/settings")
def put_settings_admin(
    body: SettingsIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    for key, value in body.values.items():
        if key in {"egress"}:
            continue
        row = db.get(SystemSetting, key)
        if row is None:
            row = SystemSetting(key=key, value=str(value))
            db.add(row)
        else:
            row.value = str(value)
    audit(db, actor.id, actor.org_id, "settings.update", "system_settings")
    db.commit()
    return {"ok": True}


@router.get("/egress")
def get_egress(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    live = overlay_live_settings(config, db)
    egress = live.get("egress") or {}
    return {
        "allowlist": egress.get("allowlist") or [],
        "allow_public_endpoints": bool(egress.get("allow_public_endpoints")),
        "network_mode": egress.get("network_mode") or "private",
    }


@router.put("/egress")
def put_egress(
    body: EgressIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    config: dict = Depends(settings_dep),
) -> dict:
    import json

    live = overlay_live_settings(config, db)
    egress = dict(live.get("egress") or {})
    if body.allowlist is not None:
        egress["allowlist"] = [str(x).strip() for x in body.allowlist if str(x).strip()]
    if body.allow_public_endpoints is not None:
        egress["allow_public_endpoints"] = bool(body.allow_public_endpoints)
    if body.network_mode:
        egress["network_mode"] = body.network_mode
    row = db.get(SystemSetting, "egress")
    payload = json.dumps(
        {
            "allowlist": egress.get("allowlist") or [],
            "allow_public_endpoints": bool(egress.get("allow_public_endpoints")),
            "network_mode": egress.get("network_mode") or "private",
        }
    )
    if row is None:
        db.add(SystemSetting(key="egress", value=payload))
    else:
        row.value = payload
    audit(db, actor.id, actor.org_id, "egress.update", "egress")
    db.commit()
    return {
        "allowlist": egress.get("allowlist") or [],
        "allow_public_endpoints": bool(egress.get("allow_public_endpoints")),
        "network_mode": egress.get("network_mode") or "private",
    }


@router.get("/users")
def admin_users(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    from donna_api.deps import roles_for

    users = db.query(User).filter(User.org_id == actor.org_id).all()
    return {
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "display_name": u.display_name,
                "is_active": u.is_active,
                "roles": roles_for(db, u),
            }
            for u in users
        ]
    }


@router.get("/groups")
def admin_groups(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    groups = db.query(Group).filter(Group.org_id == actor.org_id).all()
    return {"groups": [{"id": g.id, "name": g.name, "description": g.description} for g in groups]}


@router.get("/rbac")
def admin_rbac(actor: Actor = Depends(require_role("app_admin"))) -> dict:
    # Command Center / usage aggregates stay app_admin-only (Security Admin maps here until role matrix expands).
    return {
        "roles": list(ROLES),
        "command_center": {"roles": ["app_admin"], "export": "local_csv_only"},
    }


@router.get("/audit")
def list_audit(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    rows = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(100).all()
    return {
        "events": [
            {
                "id": e.id,
                "action": e.action,
                "entity": e.entity,
                "entity_id": e.entity_id,
                "detail": e.detail,
                "created_at": e.created_at.isoformat() if e.created_at else "",
            }
            for e in rows
        ]
    }


# --- Command Center usage aggregates (cc-2; local Postgres only) ---


def _usage_filters(
    user_id: str | None = Query(None),
    group_id: str | None = Query(None),
    business_unit_id: str | None = Query(None),
    model_name: str | None = Query(None),
    window: str = Query("week"),
) -> dict:
    return {
        "window": window,
        "user_id": user_id,
        "group_id": group_id,
        "business_unit_id": business_unit_id,
        "model_name": model_name,
    }


@router.get("/usage/summary")
def admin_usage_summary(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_summary(db, org_id=actor.org_id, **filters)


@router.get("/usage/by-user")
def admin_usage_by_user(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_by_user(db, org_id=actor.org_id, **filters)


@router.get("/usage/by-group")
def admin_usage_by_group(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_by_group(db, org_id=actor.org_id, **filters)


@router.get("/usage/by-model")
def admin_usage_by_model(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_by_model(db, org_id=actor.org_id, **filters)


@router.get("/usage/by-business-unit")
def admin_usage_by_business_unit(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_by_business_unit(db, org_id=actor.org_id, **filters)


@router.get("/usage/active-users")
def admin_usage_active_users(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_active_users(db, org_id=actor.org_id, **filters)


@router.get("/usage/matters-overview")
def admin_usage_matters_overview(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_matter_overview(db, org_id=actor.org_id, **filters)


@router.get("/usage/files-per-matter")
def admin_usage_files_per_matter(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_files_per_matter(db, org_id=actor.org_id, **filters)


@router.get("/usage/by-matter")
def admin_usage_by_matter(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> dict:
    return usage_by_matter(db, org_id=actor.org_id, **filters)


@router.get("/usage/export.csv")
def admin_usage_export_csv(
    dataset: str = Query("by-user"),
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    filters: dict = Depends(_usage_filters),
) -> Response:
    """Local CSV download for Command Center (no phone-home analytics)."""
    filename, body = usage_export_csv(db, org_id=actor.org_id, dataset=dataset, **filters)
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    }
    return Response(content=body, media_type="text/csv; charset=utf-8", headers=headers)


# --- Admin Debug (CH4; app_admin; local runs only, no host disk dumps) ---


@router.get("/debug/runs")
def admin_debug_runs(
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
    failed: bool = Query(False),
    limit: int = Query(50, ge=1, le=100),
) -> dict:
    rows = list_debug_runs(db, org_id=actor.org_id, failed_only=failed, limit=limit)
    return {"runs": rows, "local_only": True}


@router.get("/debug/runs/{run_id}")
def admin_debug_run_detail(
    run_id: str,
    source: str = Query(..., description="agent | journal | workflow"),
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    row = get_debug_run(db, org_id=actor.org_id, run_id=run_id, source=source)
    return {"run": row, "local_only": True}


@router.get("/debug/functions")
def admin_debug_functions(
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    """Per-function local API paths for Prompts/Playbook/Workflow/Fill/Preview."""
    _ = actor
    return {"functions": list(LA_FUNCTIONS), "local_only": True}

