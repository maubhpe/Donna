"""AM2: persist which models are enabled per agent role (assistant / worker / embedder)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import Agent, Provider, RoleModelEnable

ROLES = ("assistant", "worker", "embedder")
SINGLE_SELECT_ROLES = frozenset({"worker", "embedder"})
# Empty model_name marks the per-role provider On/Off row (not a model).
PROVIDER_FLAG = ""


class ModelsError(ValueError):
    pass


def _require_role(role: str) -> str:
    r = (role or "").strip().lower()
    if r not in ROLES:
        raise ModelsError("role must be assistant, worker, or embedder")
    return r


def _provider(db: Session, org_id: str, provider_id: str) -> Provider:
    p = db.get(Provider, provider_id)
    if p is None or p.org_id != org_id:
        raise ModelsError("provider not found")
    return p


def _flag(
    db: Session, org_id: str, role: str, provider_id: str, model_name: str
) -> RoleModelEnable | None:
    return (
        db.query(RoleModelEnable)
        .filter(
            RoleModelEnable.org_id == org_id,
            RoleModelEnable.role == role,
            RoleModelEnable.provider_id == provider_id,
            RoleModelEnable.model_name == model_name,
        )
        .first()
    )


def _upsert(
    db: Session,
    org_id: str,
    role: str,
    provider_id: str,
    model_name: str,
    enabled: bool,
) -> RoleModelEnable:
    row = _flag(db, org_id, role, provider_id, model_name)
    if row is None:
        row = RoleModelEnable(
            org_id=org_id,
            role=role,
            provider_id=provider_id,
            model_name=model_name,
            enabled=enabled,
        )
        db.add(row)
    else:
        row.enabled = enabled
    db.flush()
    return row


def is_provider_on(db: Session, org_id: str, role: str, provider_id: str) -> bool:
    row = _flag(db, org_id, role, provider_id, PROVIDER_FLAG)
    return bool(row and row.enabled)


def is_model_on(db: Session, org_id: str, role: str, provider_id: str, model_name: str) -> bool:
    row = _flag(db, org_id, role, provider_id, model_name)
    return bool(row and row.enabled)


def set_provider_enabled(
    db: Session, org_id: str, role: str, provider_id: str, enabled: bool
) -> None:
    role = _require_role(role)
    _provider(db, org_id, provider_id)
    _upsert(db, org_id, role, provider_id, PROVIDER_FLAG, enabled)
    _sync_bound_agents(db, org_id)


def _disable_role_models(db: Session, org_id: str, role: str) -> None:
    db.flush()
    rows = (
        db.query(RoleModelEnable)
        .filter(
            RoleModelEnable.org_id == org_id,
            RoleModelEnable.role == role,
            RoleModelEnable.model_name != PROVIDER_FLAG,
        )
        .all()
    )
    for row in rows:
        row.enabled = False


def set_model_enabled(
    db: Session,
    org_id: str,
    role: str,
    provider_id: str,
    model_name: str,
    enabled: bool,
) -> None:
    role = _require_role(role)
    _provider(db, org_id, provider_id)
    name = (model_name or "").strip()
    if not name:
        raise ModelsError("model_name is required")
    if enabled and role in SINGLE_SELECT_ROLES:
        _disable_role_models(db, org_id, role)
        _upsert(db, org_id, role, provider_id, PROVIDER_FLAG, True)
    _upsert(db, org_id, role, provider_id, name, enabled)
    if enabled and role == "embedder":
        from donna_api.routers.admin import apply_embed_choice

        apply_embed_choice(db, provider_id, name)
    _sync_bound_agents(db, org_id)


def set_provider_models(
    db: Session, org_id: str, role: str, provider_id: str, enabled: bool
) -> None:
    """Assistant All / None — flip only this provider's models."""
    role = _require_role(role)
    if role != "assistant":
        raise ModelsError("All/None is only available for Assistant")
    p = _provider(db, org_id, provider_id)
    names = [m.name for m in (p.models or []) if m.name]
    for name in names:
        _upsert(db, org_id, role, provider_id, name, enabled)
    if enabled:
        _upsert(db, org_id, role, provider_id, PROVIDER_FLAG, True)
    _sync_bound_agents(db, org_id)


def _enabled_models(db: Session, org_id: str, role: str) -> list[tuple[Provider, str]]:
    db.flush()
    providers = {p.id: p for p in db.query(Provider).filter(Provider.org_id == org_id).all()}
    rows = (
        db.query(RoleModelEnable)
        .filter(
            RoleModelEnable.org_id == org_id,
            RoleModelEnable.role == role,
            RoleModelEnable.enabled.is_(True),
            RoleModelEnable.model_name != PROVIDER_FLAG,
        )
        .all()
    )
    out: list[tuple[Provider, str]] = []
    for row in rows:
        p = providers.get(row.provider_id)
        if p is None or not p.enabled:
            continue
        if not is_provider_on(db, org_id, role, p.id):
            continue
        out.append((p, row.model_name))
    return out


def _chief(db: Session, org_id: str) -> Agent | None:
    return db.query(Agent).filter(Agent.org_id == org_id, Agent.kind.in_(["legal_assistant", "chief_of_staff"])).first()


def _legal_worker(db: Session, org_id: str) -> Agent | None:
    rows = db.query(Agent).filter(Agent.org_id == org_id).all()
    return next(
        (
            a
            for a in rows
            if a.kind not in ("legal_assistant", "chief_of_staff")
            and (a.worker_type in ("specialist_worker", "legal_worker") or a.name in ("Specialist Worker", "Legal Worker"))
        ),
        None,
    )


def _sync_bound_agents(db: Session, org_id: str) -> None:
    picks = _enabled_models(db, org_id, "assistant")
    cos = _chief(db, org_id)
    if cos is not None:
        current = (cos.provider_id or "", cos.model_name or "")
        allowed = {(p.id, name) for p, name in picks}
        if current not in allowed:
            if picks:
                p, name = picks[0]
                cos.provider_id = p.id
                cos.model_name = name
            else:
                cos.provider_id = None
                cos.model_name = ""
    worker_picks = _enabled_models(db, org_id, "worker")
    worker = _legal_worker(db, org_id)
    if worker is not None:
        if worker_picks:
            p, name = worker_picks[0]
            worker.provider_id = p.id
            worker.model_name = name
        else:
            worker.provider_id = None
            worker.model_name = ""


def list_models_admin(db: Session, org_id: str) -> dict:
    db.flush()
    providers = db.query(Provider).filter(Provider.org_id == org_id).all()
    flags = db.query(RoleModelEnable).filter(RoleModelEnable.org_id == org_id).all()
    by_role: dict[str, dict] = {r: {"providers": {}, "models": []} for r in ROLES}
    for flag in flags:
        bucket = by_role.get(flag.role)
        if bucket is None:
            continue
        if flag.model_name == PROVIDER_FLAG:
            bucket["providers"][flag.provider_id] = bool(flag.enabled)
        else:
            bucket["models"].append(
                {
                    "provider_id": flag.provider_id,
                    "name": flag.model_name,
                    "enabled": bool(flag.enabled),
                }
            )
    return {
        "providers": [
            {
                "id": p.id,
                "name": p.name,
                "enabled": p.enabled,
                "models": [{"id": m.id, "name": m.name, "kind": m.kind} for m in p.models],
            }
            for p in providers
        ],
        "assignments": by_role,
    }


def list_assistant_picker(db: Session, org_id: str) -> list[dict]:
    out: list[dict] = []
    for p, name in _enabled_models(db, org_id, "assistant"):
        pname = p.name or "Provider"
        out.append(
            {
                "id": f"{p.id}::{name}",
                "provider_id": p.id,
                "provider_name": pname,
                "name": name,
                "label": f"{pname} - {name}",
            }
        )
    return out


def apply_patch(
    db: Session,
    org_id: str,
    *,
    role: str,
    provider_id: str,
    provider_enabled: bool | None = None,
    model_name: str | None = None,
    model_enabled: bool | None = None,
    set_all: bool | None = None,
    set_none: bool | None = None,
) -> dict:
    role = _require_role(role)
    if set_all:
        set_provider_models(db, org_id, role, provider_id, True)
    elif set_none:
        set_provider_models(db, org_id, role, provider_id, False)
    elif model_name is not None:
        if model_enabled is None:
            raise ModelsError("model_enabled is required")
        set_model_enabled(db, org_id, role, provider_id, model_name, bool(model_enabled))
    elif provider_enabled is not None:
        set_provider_enabled(db, org_id, role, provider_id, bool(provider_enabled))
    else:
        raise ModelsError("nothing to update")
    return list_models_admin(db, org_id)
