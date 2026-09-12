from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.agent_defaults import default_instructions_for
from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, require_role
from donna_api.models import Agent, AgentBinding, Skill
from donna_api.role_models import list_assistant_picker

router = APIRouter(tags=["agents"])


class AgentIn(BaseModel):
    name: str
    kind: str = "worker"
    worker_type: str = "custom"
    instructions: str = ""
    provider_id: str | None = None
    model_name: str = ""
    fallback_provider_id: str | None = None
    fallback_model_name: str = ""
    enabled: bool = True
    idle: bool = True
    skill_ids: list[str] = []


@router.get("/agents")
def list_agents(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    rows = db.query(Agent).filter(Agent.org_id == actor.org_id).all()
    return {
        "agents": [
            {
                "id": a.id,
                "name": a.name,
                "kind": a.kind,
                "worker_type": a.worker_type,
                "model_name": a.model_name,
                "fallback_model_name": a.fallback_model_name,
                "provider_id": a.provider_id,
                "fallback_provider_id": a.fallback_provider_id,
                "enabled": a.enabled,
                "idle": a.idle,
                "instructions": a.instructions,
                "skill_ids": [b.skill_id for b in db.query(AgentBinding).filter(AgentBinding.agent_id == a.id)],
            }
            for a in rows
        ]
    }


@router.post("/agents")
def create_agent(
    body: AgentIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    if body.kind in ("legal_assistant", "chief_of_staff") and db.query(Agent).filter(Agent.org_id == actor.org_id, Agent.kind.in_(["legal_assistant", "chief_of_staff"])).first():
        raise HTTPException(status_code=409, detail="Legal Assistant already exists")
    instructions = (body.instructions or "").strip()
    if not instructions:
        instructions = default_instructions_for(kind=body.kind, worker_type=body.worker_type)
    a = Agent(
        org_id=actor.org_id,
        name=body.name,
        kind=body.kind,
        worker_type=body.worker_type,
        instructions=instructions,
        provider_id=body.provider_id,
        model_name=body.model_name,
        fallback_provider_id=body.fallback_provider_id,
        fallback_model_name=body.fallback_model_name,
        enabled=body.enabled,
        idle=body.idle,
    )
    db.add(a)
    db.flush()
    for sid in body.skill_ids:
        if db.get(Skill, sid):
            db.add(AgentBinding(agent_id=a.id, skill_id=sid))
    audit(db, actor.id, actor.org_id, "agent.create", "agent", a.id)
    db.commit()
    return {"agent": {"id": a.id, "name": a.name}}


@router.patch("/agents/{agent_id}")
def update_agent(
    agent_id: str,
    body: AgentIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("app_admin")),
) -> dict:
    a = db.get(Agent, agent_id)
    if a is None or a.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="agent not found")
    a.name = body.name
    a.instructions = body.instructions
    a.provider_id = body.provider_id
    a.model_name = body.model_name
    a.fallback_provider_id = body.fallback_provider_id
    a.fallback_model_name = body.fallback_model_name
    a.enabled = body.enabled
    a.idle = body.idle
    db.query(AgentBinding).filter(AgentBinding.agent_id == a.id).delete()
    for sid in body.skill_ids:
        if db.get(Skill, sid):
            db.add(AgentBinding(agent_id=a.id, skill_id=sid))
    db.commit()
    return {"ok": True}


@router.get("/models/assistant")
def list_assistant_models(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    """Lawyer-facing Legal Assistant picker: Assistant-enabled models only."""
    return {"models": list_assistant_picker(db, actor.org_id)}
