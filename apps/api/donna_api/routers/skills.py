from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, require_role, settings_dep
from donna_api.models import AgentBinding, Skill
from donna_api.skills_catalog import _parse_front_matter
from donna_api.skills_exec import SkillDenied, assert_skill_runnable, refuse_restricted_enable, render_skill_md, RESTRICTED_SLUGS
from donna_api.tools import ToolDenied, assert_tool_allowed

router = APIRouter(tags=["skills"])


class SkillIn(BaseModel):
    slug: str
    name: str
    description: str = ""
    body: str = ""
    enabled: bool = False
    closed: bool = True
    requires_egress: bool = False


class SkillPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    body: str | None = None
    enabled: bool | None = None
    closed: bool | None = None
    requires_egress: bool | None = None


class ImportIn(BaseModel):
    markdown: str
    enabled: bool | None = None


class ExecuteIn(BaseModel):
    matter_id: str | None = None
    query: str = ""
    file_id: str | None = None


def _out(s: Skill) -> dict:
    return {
        "id": s.id,
        "slug": s.slug,
        "name": s.name,
        "enabled": s.enabled,
        "closed": s.closed,
        "description": s.description,
        "body": s.body,
        "requires_egress": s.requires_egress,
    }


@router.get("/skills")
def list_skills(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    rows = db.query(Skill).all()
    return {"skills": [_out(s) for s in rows]}


@router.post("/skills")
def create_skill(
    body: SkillIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    slug = body.slug.strip()
    if not slug:
        raise HTTPException(status_code=400, detail="slug required")
    if db.query(Skill).filter(Skill.slug == slug).first():
        raise HTTPException(status_code=409, detail="slug already exists")
    if body.enabled:
        try:
            refuse_restricted_enable(slug)
        except SkillDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    s = Skill(
        slug=slug,
        name=body.name,
        description=body.description,
        body=body.body,
        enabled=body.enabled if slug not in RESTRICTED_SLUGS else False,
        closed=body.closed and slug not in RESTRICTED_SLUGS,
        requires_egress=body.requires_egress or slug in RESTRICTED_SLUGS,
    )
    if slug in RESTRICTED_SLUGS:
        s.enabled = False
        s.closed = False
        s.requires_egress = True
    db.add(s)
    audit(db, actor.id, actor.org_id, "skill.create", "skill")
    db.commit()
    db.refresh(s)
    return {"skill": _out(s)}


@router.get("/skills/{skill_id}")
def get_skill(skill_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    return {"skill": _out(s)}


@router.patch("/skills/{skill_id}")
def patch_skill(
    skill_id: str,
    body: SkillPatch,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    if body.name is not None:
        s.name = body.name
    if body.description is not None:
        s.description = body.description
    if body.body is not None:
        s.body = body.body
    if body.closed is not None:
        s.closed = body.closed
    if body.requires_egress is not None:
        s.requires_egress = body.requires_egress
    if body.enabled is not None:
        if body.enabled:
            try:
                refuse_restricted_enable(s.slug)
            except SkillDenied as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        s.enabled = body.enabled
    db.commit()
    return {"skill": _out(s)}


@router.post("/skills/{skill_id}/enable")
def enable_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    try:
        refuse_restricted_enable(s.slug)
    except SkillDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    s.enabled = True
    audit(db, actor.id, actor.org_id, "skill.enable", "skill", s.id)
    db.commit()
    return {"skill": _out(s)}


@router.post("/skills/{skill_id}/disable")
def disable_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    s.enabled = False
    audit(db, actor.id, actor.org_id, "skill.disable", "skill", s.id)
    db.commit()
    return {"skill": _out(s)}


@router.delete("/skills/{skill_id}")
def delete_skill(
    skill_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    db.query(AgentBinding).filter(AgentBinding.skill_id == s.id).delete()
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.get("/skills/{skill_id}/export")
def export_skill(skill_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
        raise HTTPException(status_code=404, detail="skill not found")
    return {"markdown": render_skill_md(s), "slug": s.slug}


@router.post("/skills/import")
def import_skill(
    body: ImportIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    meta = _parse_front_matter(body.markdown)
    slug = str(meta.get("id") or "").strip()
    if not slug:
        raise HTTPException(status_code=400, detail="SKILL.md missing id")
    name = str(meta.get("name") or slug)
    enabled = body.enabled if body.enabled is not None else bool(meta.get("enabled_default", False))
    requires = bool(meta.get("requires_egress"))
    if slug in RESTRICTED_SLUGS:
        enabled = False
        requires = True
    existing = db.query(Skill).filter(Skill.slug == slug).first()
    if existing is None:
        existing = Skill(slug=slug)
        db.add(existing)
    existing.name = name
    existing.description = (meta.get("body") or "")[:400]
    existing.body = body.markdown
    existing.enabled = enabled
    existing.closed = slug not in RESTRICTED_SLUGS
    existing.requires_egress = requires
    audit(db, actor.id, actor.org_id, "skill.import", "skill")
    db.commit()
    db.refresh(existing)
    return {"skill": _out(existing)}


@router.post("/skills/{skill_id}/execute")
def execute_skill(
    skill_id: str,
    body: ExecuteIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    s = db.get(Skill, skill_id) or db.query(Skill).filter(Skill.slug == skill_id).first()
    if s is None:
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
        "extract_clauses": "extract_clauses",
        "redline_docx": "redline_docx",
        "draft_counsel_memo": "draft_counsel_memo",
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
