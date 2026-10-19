from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, require_role, settings_dep
from donna_api.models import AgentBinding, Skill
from donna_api.skills_catalog import _parse_front_matter
from donna_api.skills_defaults import default_body_markdown, load_disk_pack
from donna_api.connectors_gate import (
    sync_connector_on_skill_disable,
    sync_connector_on_skill_enable,
)
from donna_api.skills_exec import (
    EGRESS_SKILL_SLUGS,
    RESTRICTED_SLUGS,
    SkillDenied,
    assert_skill_runnable,
    is_egress_skill,
    refuse_restricted_enable,
    render_skill_md,
)
from donna_api.tools import ToolDenied, assert_tool_allowed
from donna_connectors.policy import ConnectorDenied

router = APIRouter(tags=["skills"])

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,118}$")


class SkillIn(BaseModel):
    slug: str
    name: str
    description: str = ""
    body: str = ""
    enabled: bool = False
    closed: bool = True
    requires_egress: bool = False
    scope: str = "user"  # user | firm (system only via seed/builtin)


class SkillPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    body: str | None = None
    enabled: bool | None = None
    closed: bool | None = None
    requires_egress: bool | None = None


class PackFileIn(BaseModel):
    """One file from a local pack folder upload (name/path + text content)."""
    name: str = ""
    path: str = ""
    content: str = ""


class ImportIn(BaseModel):
    """Local skill / pack import. Fail closed on license.

    Prefer user scope for Import New Skill. Firm only when app_admin sets scope=firm.
    AussieAgentsSkills catalog waits on SPDX — not imported here.
    """
    markdown: str = ""
    enabled: bool | None = None
    slug: str | None = None
    name: str | None = None
    # user (default) | firm (admin + explicit only)
    scope: str | None = None
    # Optional licence when front matter omits it (same licence rule applies).
    license: str | None = None
    # Folder-like pack: list of {name|path, content} including SKILL.md (+ optional pack.yaml).
    files: list[PackFileIn] | None = None


class InheritIn(BaseModel):
    """Optional overrides when copying a firm skill into the caller's user catalog."""
    enabled: bool | None = None
    name: str | None = None
    slug: str | None = None


class ExecuteIn(BaseModel):
    matter_id: str | None = None
    query: str = ""
    file_id: str | None = None


def _scope_of(s: Skill) -> str:
    raw = str(getattr(s, "scope", "") or "").strip().lower()
    if raw in {"system", "user", "firm"}:
        return raw
    if bool(s.builtin):
        return "system"
    return "user"


def _kind(s: Skill) -> str:
    return _scope_of(s)


def _can_see(s: Skill, actor: Actor) -> bool:
    if s.builtin or _scope_of(s) == "system":
        return True
    if _scope_of(s) == "firm":
        # Firm catalog is org-visible locally (admin UI manages; lawyers may use when enabled).
        return actor.has("lawyer") or actor.has("app_admin")
    if s.owner_user_id is None:
        # Legacy / shared user skill — visible to org lawyers locally.
        return True
    return s.owner_user_id == actor.id


def _can_edit(s: Skill, actor: Actor) -> bool:
    if s.builtin or _scope_of(s) == "system":
        return actor.has("lawyer")
    if _scope_of(s) == "firm":
        # Firm catalog mutations are Administration-only (N2).
        return actor.has("app_admin")
    if s.owner_user_id is None:
        return actor.has("lawyer")
    return s.owner_user_id == actor.id and actor.has("lawyer")


def _can_mutate_firm(actor: Actor) -> bool:
    return actor.has("app_admin")


def _can_delete(s: Skill, actor: Actor, config: dict | None = None) -> bool:
    if s.builtin or _scope_of(s) == "system":
        return False
    if _scope_of(s) == "firm":
        # Seeded firm packs with disk defaults stay; custom firm rows removable by admin.
        if load_disk_pack(s.slug, config or {}) is not None:
            return False
        return actor.has("app_admin")
    if actor.has("app_admin"):
        return True
    if not actor.has("lawyer"):
        return False
    if s.owner_user_id is None:
        return True
    return s.owner_user_id == actor.id


def _has_disk_default(s: Skill, config: dict) -> bool:
    return load_disk_pack(s.slug, config) is not None


def _out(s: Skill, config: dict | None = None) -> dict:
    conf = config or {}
    revertible = _has_disk_default(s, conf)
    kind = _kind(s)
    if bool(s.builtin) or kind == "system":
        deletable = False
    elif kind == "firm":
        deletable = not revertible
    else:
        deletable = True
    tools: list[str] = []
    raw_tools = getattr(s, "tools_json", None) or "[]"
    try:
        import json as _json

        parsed = _json.loads(raw_tools) if isinstance(raw_tools, str) else raw_tools
        if isinstance(parsed, list):
            tools = [str(t).strip() for t in parsed if str(t).strip()]
    except Exception:
        tools = []
    return {
        "id": s.id,
        "slug": s.slug,
        "name": s.name,
        "enabled": s.enabled,
        "closed": s.closed,
        "description": s.description,
        "body": s.body,
        "tools": tools,
        "requires_egress": s.requires_egress,
        "builtin": bool(s.builtin),
        "kind": kind,
        "scope": kind,
        "owner_user_id": s.owner_user_id,
        "revertible": revertible,
        "deletable": deletable,
    }


def _normalize_slug(raw: str) -> str:
    slug = (raw or "").strip().lower().replace(" ", "_")
    if not slug or not _SLUG_RE.match(slug):
        raise HTTPException(status_code=400, detail="invalid slug (use lowercase letters, digits, _-)")
    return slug


def _user_slug_from_firm(firm_slug: str, db: Session, preferred: str | None = None) -> str:
    """Build a user-owned slug that does not collide with firm- catalog prefixes."""
    if preferred:
        base = _normalize_slug(preferred)
    else:
        base = (firm_slug or "").strip().lower()
        for prefix in ("firm-", "firm_"):
            if base.startswith(prefix):
                base = base[len(prefix) :]
                break
        base = base.replace("-", "_")
        if not base or not _SLUG_RE.match(base):
            base = "inherited_skill"
    # Never keep a firm- / firm_ prefix on the user copy (avoids catalog collisions).
    for prefix in ("firm-", "firm_"):
        if base.startswith(prefix):
            base = base[len(prefix) :] or "inherited_skill"
            break
    if base.startswith("firm_") or base.startswith("firm-"):
        base = "inherited_" + base
    if not _SLUG_RE.match(base):
        base = "inherited_skill"
    candidate = base
    n = 2
    while db.query(Skill).filter(Skill.slug == candidate).first() is not None:
        suffix = f"_{n}"
        candidate = (base[: max(1, 119 - len(suffix))] + suffix)
        n += 1
        if n > 500:
            raise HTTPException(status_code=409, detail="could not allocate a unique user slug")
    return candidate


def _get_skill(db: Session, skill_id: str) -> Skill | None:
    return db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()


@router.get("/skills")
def list_skills(
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    rows = [s for s in db.query(Skill).order_by(Skill.name).all() if _can_see(s, actor)]
    system_skills = [_out(s, config) for s in rows if _scope_of(s) == "system" or s.builtin]
    firm_skills = [_out(s, config) for s in rows if _scope_of(s) == "firm" and not s.builtin]
    user_skills = [
        _out(s, config)
        for s in rows
        if _scope_of(s) == "user" and not s.builtin
    ]
    from donna_harness.loop import closed_tools_catalog

    closed_tools = closed_tools_catalog()
    return {
        "skills": [_out(s, config) for s in rows],
        "system_skills": system_skills,
        "firm_skills": firm_skills,
        "user_skills": user_skills,
        "closed_tools": closed_tools,
    }


@router.post("/skills")
def create_skill(
    body: SkillIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    slug = _normalize_slug(body.slug)
    if db.query(Skill).filter(Skill.slug == slug).first():
        raise HTTPException(status_code=409, detail="slug already exists")
    scope = str(body.scope or "user").strip().lower()
    if scope not in {"user", "firm"}:
        raise HTTPException(status_code=400, detail="scope must be user or firm")
    if scope == "firm" and not _can_mutate_firm(actor):
        raise HTTPException(status_code=403, detail="not allowed to create firm skills")
    if body.enabled:
        try:
            refuse_restricted_enable(slug)
        except SkillDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    enabled = body.enabled if slug not in RESTRICTED_SLUGS else False
    closed = body.closed and slug not in RESTRICTED_SLUGS
    requires = body.requires_egress or slug in RESTRICTED_SLUGS or slug in EGRESS_SKILL_SLUGS
    if slug in RESTRICTED_SLUGS:
        enabled = False
        closed = False
        requires = True
    s = Skill(
        slug=slug,
        name=(body.name or slug).strip() or slug,
        description=body.description,
        body=body.body,
        enabled=enabled,
        closed=closed,
        requires_egress=requires,
        builtin=False,
        scope=scope,
        owner_user_id=None if scope == "firm" else actor.id,
    )
    db.add(s)
    audit(db, actor.id, actor.org_id, "skill.create", "skill")
    db.commit()
    db.refresh(s)
    return {"skill": _out(s, config)}


def _resolve_import_scope(requested: str | None, actor: Actor) -> str:
    """Import New Skill defaults to user; firm only if admin and explicit."""
    scope = str(requested or "user").strip().lower() or "user"
    if scope not in {"user", "firm"}:
        raise HTTPException(status_code=400, detail="scope must be user or firm")
    if scope == "firm" and not _can_mutate_firm(actor):
        raise HTTPException(status_code=403, detail="not allowed to import firm skills")
    return scope


def _upsert_imported_skill(
    *,
    db: Session,
    actor: Actor,
    config: dict,
    slug: str,
    name: str,
    markdown: str,
    description: str,
    enabled: bool,
    requires: bool,
    tools: list,
    scope: str,
    license_id: str,
) -> Skill:
    if slug in RESTRICTED_SLUGS:
        enabled = False
        requires = True
    existing = db.query(Skill).filter(Skill.slug == slug).first()
    owner_id = None if scope == "firm" else actor.id
    if existing is not None:
        if existing.builtin or _scope_of(existing) == "system":
            raise HTTPException(status_code=409, detail="cannot overwrite a system skill; use Modify instead")
        if _scope_of(existing) == "firm" and not _can_mutate_firm(actor):
            raise HTTPException(status_code=409, detail="slug already exists")
        if (
            _scope_of(existing) == "user"
            and existing.owner_user_id
            and existing.owner_user_id != actor.id
            and not actor.has("app_admin")
        ):
            raise HTTPException(status_code=409, detail="slug already exists")
        existing.name = name
        existing.description = (description or "")[:400]
        existing.body = markdown
        existing.enabled = enabled
        existing.closed = slug not in RESTRICTED_SLUGS
        existing.requires_egress = requires
        existing.builtin = False
        existing.scope = scope
        existing.owner_user_id = owner_id if scope == "firm" else (existing.owner_user_id or actor.id)
        if scope == "user" and existing.owner_user_id is None:
            existing.owner_user_id = actor.id
        existing.tools_json = json.dumps(tools or [])
        # license_id validated upstream; stored in body front matter only (thin — no DB column).
        _ = license_id
        audit(db, actor.id, actor.org_id, "skill.import", "skill", existing.id)
        return existing
    s = Skill(
        slug=slug,
        name=name,
        description=(description or "")[:400],
        body=markdown,
        enabled=enabled,
        closed=slug not in RESTRICTED_SLUGS,
        requires_egress=requires,
        tools_json=json.dumps(tools or []),
        builtin=False,
        scope=scope,
        owner_user_id=owner_id,
    )
    db.add(s)
    audit(db, actor.id, actor.org_id, "skill.import", "skill")
    return s


LICENCE_APPROVALS_KEY = "skills.licence_approvals"


def _raw_licence_approvals(db: Session, config: dict | None) -> tuple[object, object]:
    from donna_api.models import SystemSetting

    conf_skills = (config or {}).get("skills") or {}
    from_config = conf_skills.get("licence_approvals") if isinstance(conf_skills, dict) else None
    row = db.get(SystemSetting, LICENCE_APPROVALS_KEY)
    return from_config, (row.value if row is not None else None)


def licence_approvals(db: Session, config: dict | None) -> frozenset[str]:
    """Approval keys ``<skill id>|<licence>|<true|false|unset>`` (never lifts AGPL).

    Union of donna.yaml ``skills.licence_approvals`` (list) and the Administration
    settings row ``skills.licence_approvals`` (JSON list or comma text, written via
    ``PUT /v1/admin/settings``). Both default empty. Legacy bare Skill ids approve nothing.
    """
    from donna_skills.license import normalize_approvals

    from_config, from_db = _raw_licence_approvals(db, config)
    return normalize_approvals(from_config) | normalize_approvals(from_db)


def legacy_licence_approvals(db: Session, config: dict | None) -> frozenset[str]:
    """Old bare Skill-id entries still listed (they no longer approve anything)."""
    from donna_skills.license import legacy_approval_entries

    from_config, from_db = _raw_licence_approvals(db, config)
    return legacy_approval_entries(from_config) | legacy_approval_entries(from_db)


@router.post("/skills/import")
def import_skill(
    body: ImportIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    """Thin local pack / SKILL.md import under the product licence rule. No remote catalogs.

    Accepts a single SKILL.md, multi-document markdown pack, or folder-like `files`.
    MIT / BSD / Apache-2.0 (and unchanged LGPL with ``license_modified: false``) import.
    AGPL is always refused. GPL, MPL, EPL, SSPL-class, modified/unstated LGPL and
    unknown or missing SPDX are refused until an Admin adds the exact entry
    ``<skill id>|<licence>|<true|false|unset>`` to ``skills.licence_approvals``
    (Administration settings or donna.yaml). A changed id, licence or license_modified
    needs approval again.
    Admins see the licence in the error; Users get plain language only.
    """
    try:
        from donna_skills.license import LicenseDenied
        from donna_skills.pack import parse_local_pack_files, parse_local_pack_markdown
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail="skills pack library unavailable") from exc

    scope = _resolve_import_scope(body.scope, actor)
    approvals = licence_approvals(db, config)
    try:
        if body.files:
            pack = parse_local_pack_files(
                [{"name": f.name or f.path, "path": f.path or f.name, "content": f.content} for f in body.files],
                approvals,
            )
        elif (body.markdown or "").strip():
            md = body.markdown
            # Optional top-level license override when skill front matter omits license.
            if body.license:
                meta = _parse_front_matter(md)
                if not meta.get("license"):
                    md = (
                        "---\n"
                        f"license: {body.license}\n"
                        "kind: pack\n"
                        "---\n\n"
                        + md
                    )
            pack = parse_local_pack_markdown(md, approvals)
        else:
            raise HTTPException(status_code=400, detail="markdown or files required")
    except LicenseDenied as exc:
        # Admin-facing text may name the licence; Users get plain language only.
        detail = str(exc) if actor.has("app_admin") else exc.user_message
        if actor.has("app_admin") and exc.skill and exc.skill.lower() in legacy_licence_approvals(db, config):
            detail += (
                f" The old entry '{exc.skill.lower()}' (Skill id only) no longer approves anything; "
                "replace it with the entry above."
            )
        audit(db, actor.id, actor.org_id, f"skill.import.licence_{exc.klass}", "skill")
        db.commit()
        raise HTTPException(status_code=400, detail=detail) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid pack: {exc}") from exc

    members = pack.get("skills") or []
    if not members:
        raise HTTPException(status_code=400, detail="pack contains no skills")

    # Single-skill Import New Skill path: allow slug/name/enabled overrides.
    single = len(members) == 1
    imported: list[Skill] = []
    for member in members:
        slug_raw = str(body.slug or member.get("slug") or "").strip() if single else str(member.get("slug") or "").strip()
        if not slug_raw:
            raise HTTPException(status_code=400, detail="skill missing id/slug in front matter")
        slug = _normalize_slug(slug_raw)
        name = (
            str(body.name or member.get("name") or slug).strip() or slug
            if single
            else (str(member.get("name") or slug).strip() or slug)
        )
        enabled = (
            body.enabled
            if body.enabled is not None
            else bool(member.get("enabled_default", False))
        )
        requires = bool(member.get("requires_egress"))
        markdown = str(member.get("import_markdown") or member.get("raw_markdown") or "")
        if not markdown.strip():
            from donna_skills.pack import render_skill_md

            markdown = render_skill_md({**member, "enabled": enabled})
        # Ensure stored body carries canonical license in front matter when possible.
        if "license:" not in markdown[:400].lower():
            from donna_skills.pack import render_skill_md

            markdown = render_skill_md(
                {
                    "slug": slug,
                    "name": name,
                    "version": member.get("version") or "1.0.0",
                    "enabled": enabled,
                    "requires_egress": requires,
                    "tools": member.get("tools") or [],
                    "body": member.get("body") or "",
                    "scope": scope,
                    "license": member.get("license"),
                }
            )
        row = _upsert_imported_skill(
            db=db,
            actor=actor,
            config=config,
            slug=slug,
            name=name,
            markdown=markdown,
            description=str(member.get("description") or member.get("body") or "")[:400],
            enabled=enabled,
            requires=requires,
            tools=list(member.get("tools") or []),
            scope=scope,
            license_id=str(member.get("license") or ""),
        )
        imported.append(row)
    db.commit()
    for row in imported:
        db.refresh(row)
    outs = [_out(s, config) for s in imported]
    # Keep UI Import path usable: single skill still returns `skill`.
    if single:
        return {"skill": outs[0], "skills": outs, "scope": scope}
    return {"skills": outs, "skill": outs[0], "scope": scope}


@router.post("/skills/{skill_id}/inherit")
def inherit_skill(
    skill_id: str,
    body: InheritIn = InheritIn(),
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    """Copy a firm-scoped skill into a new user-owned row (N2). No live link to the firm stub."""
    src = _get_skill(db, skill_id)
    if src is None or not _can_see(src, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if _scope_of(src) != "firm":
        raise HTTPException(status_code=400, detail="only firm skills can be inherited")
    opts = body
    slug = _user_slug_from_firm(src.slug, db, preferred=opts.slug)
    if slug in RESTRICTED_SLUGS:
        raise HTTPException(status_code=403, detail="restricted skill cannot be inherited")
    enabled = bool(src.enabled) if opts.enabled is None else bool(opts.enabled)
    if enabled:
        try:
            refuse_restricted_enable(slug)
        except SkillDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    name = (opts.name or src.name or slug).strip() or slug
    copy = Skill(
        slug=slug,
        name=name,
        description=src.description or "",
        body=src.body or "",
        enabled=enabled,
        closed=bool(src.closed) and slug not in RESTRICTED_SLUGS,
        requires_egress=bool(src.requires_egress) or slug in RESTRICTED_SLUGS or slug in EGRESS_SKILL_SLUGS,
        tools_json=getattr(src, "tools_json", None) or "[]",
        builtin=False,
        scope="user",
        owner_user_id=actor.id,
    )
    db.add(copy)
    audit(db, actor.id, actor.org_id, "skill.inherit", "skill", src.id)
    db.commit()
    db.refresh(copy)
    return {"skill": _out(copy, config), "source_skill_id": src.id}


@router.get("/skills/{skill_id}")
def get_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    return {"skill": _out(s, config)}


@router.patch("/skills/{skill_id}")
def patch_skill(
    skill_id: str,
    body: SkillPatch,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if not _can_edit(s, actor):
        raise HTTPException(status_code=403, detail="not allowed to modify this skill")
    if body.name is not None:
        s.name = body.name
    if body.description is not None:
        s.description = body.description
    if body.body is not None:
        s.body = body.body
    if body.closed is not None and not s.builtin:
        s.closed = body.closed
    if body.requires_egress is not None and not s.builtin:
        s.requires_egress = body.requires_egress
    if body.enabled is not None:
        if body.enabled:
            try:
                refuse_restricted_enable(s.slug)
            except SkillDenied as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            if is_egress_skill(s.slug) and not actor.has("app_admin"):
                raise HTTPException(
                    status_code=403,
                    detail="only Admin can enable egress tools (System Tools)",
                )
            if is_egress_skill(s.slug):
                try:
                    sync_connector_on_skill_enable(db, actor.org_id, s.slug)
                except ConnectorDenied as exc:
                    raise HTTPException(status_code=403, detail=str(exc)) from exc
                s.requires_egress = True
        elif body.enabled is False and is_egress_skill(s.slug):
            sync_connector_on_skill_disable(db, actor.org_id, s.slug)
        s.enabled = body.enabled
    audit(db, actor.id, actor.org_id, "skill.patch", "skill", s.id)
    db.commit()
    db.refresh(s)
    return {"skill": _out(s, config)}


@router.post("/skills/{skill_id}/enable")
def enable_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if _scope_of(s) == "firm" and not _can_mutate_firm(actor):
        raise HTTPException(status_code=403, detail="not allowed to enable firm skills")
    if _scope_of(s) == "user" and s.owner_user_id and s.owner_user_id != actor.id and not actor.has("app_admin"):
        raise HTTPException(status_code=403, detail="not allowed to enable this skill")
    try:
        refuse_restricted_enable(s.slug)
    except SkillDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if is_egress_skill(s.slug) and not actor.has("app_admin"):
        raise HTTPException(
            status_code=403,
            detail="only Admin can enable egress tools (System Tools)",
        )
    if is_egress_skill(s.slug):
        try:
            sync_connector_on_skill_enable(db, actor.org_id, s.slug)
        except ConnectorDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        s.requires_egress = True
    s.enabled = True
    audit(db, actor.id, actor.org_id, "skill.enable", "skill", s.id)
    db.commit()
    return {"skill": _out(s, config)}


@router.post("/skills/{skill_id}/disable")
def disable_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if _scope_of(s) == "firm" and not _can_mutate_firm(actor):
        raise HTTPException(status_code=403, detail="not allowed to disable firm skills")
    if _scope_of(s) == "user" and s.owner_user_id and s.owner_user_id != actor.id and not actor.has("app_admin"):
        raise HTTPException(status_code=403, detail="not allowed to disable this skill")
    s.enabled = False
    if is_egress_skill(s.slug):
        sync_connector_on_skill_disable(db, actor.org_id, s.slug)
    audit(db, actor.id, actor.org_id, "skill.disable", "skill", s.id)
    db.commit()
    return {"skill": _out(s, config)}


@router.delete("/skills/{skill_id}")
def delete_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if s.builtin or _scope_of(s) == "system":
        raise HTTPException(status_code=403, detail="system skills cannot be deleted")
    if not _can_delete(s, actor, config):
        raise HTTPException(status_code=403, detail="not allowed to delete this skill")
    db.query(AgentBinding).filter(AgentBinding.skill_id == s.id).delete()
    db.delete(s)
    audit(db, actor.id, actor.org_id, "skill.delete", "skill", skill_id)
    db.commit()
    return {"ok": True}


@router.get("/skills/{skill_id}/export")
def export_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    return {"markdown": render_skill_md(s), "slug": s.slug}



@router.post("/skills/{skill_id}/revert")
def revert_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    if not _can_edit(s, actor):
        raise HTTPException(status_code=403, detail="not allowed to revert this skill")
    pack = load_disk_pack(s.slug, config)
    if pack is None:
        raise HTTPException(status_code=400, detail="no default SKILL.md on disk for this skill")
    s.name = str(pack.get("name") or s.name)
    s.description = str(pack.get("description") or "")[:400]
    s.body = default_body_markdown(pack)
    s.requires_egress = bool(pack.get("requires_egress"))
    s.tools_json = json.dumps(pack.get("tools") or [])
    if s.builtin or _scope_of(s) in {"system", "firm"}:
        # Keep closed defaults for known closed tools; restricted stay off.
        if s.slug in RESTRICTED_SLUGS:
            s.enabled = False
            s.closed = False
            s.requires_egress = True
        elif pack.get("enabled_default") is not None:
            s.enabled = bool(pack.get("enabled_default"))
            s.closed = bool(pack.get("closed", s.closed))
        if _scope_of(s) == "firm" or str(pack.get("scope") or "").lower() == "firm":
            s.scope = "firm"
            s.builtin = False
            s.owner_user_id = None
    audit(db, actor.id, actor.org_id, "skill.revert", "skill", s.id)
    db.commit()
    db.refresh(s)
    return {"skill": _out(s, config)}


@router.post("/skills/{skill_id}/execute")
def execute_skill(
    skill_id: str,
    body: ExecuteIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    s = _get_skill(db, skill_id)
    if s is None or not _can_see(s, actor):
        raise HTTPException(status_code=404, detail="skill not found")
    try:
        assert_skill_runnable(s, actor, config)
    except SkillDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    from donna_api.routers.chat import ToolIn, invoke_closed_tool

    tools = {
        "read_matter_files": "list_files",
        "search_vault": "vault_search",
        "cite_sources": "cite",
        "write_deliverable": "write_output",
    }
    tool_name = tools.get(s.slug)
    if tool_name is None:
        try:
            assert_tool_allowed(s.slug)
        except ToolDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail="skill has no closed tool")
    return invoke_closed_tool(
        ToolIn(name=tool_name, matter_id=body.matter_id, query=body.query, file_id=body.file_id),
        db=db,
        actor=actor,
        config=config,
    )
