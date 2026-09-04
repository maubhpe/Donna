from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, require_role, settings_dep
from donna_api.models import ReviewTable, Skill, Workflow, WorkflowRun
from donna_api.review_tables import ReviewSchemaError, parse_schema, run_review
from donna_api.routers.matters import _get_matter
from donna_api.skills_exec import SkillDenied, assert_skill_runnable

router = APIRouter(prefix="/workflows", tags=["workflows"])


class WorkflowIn(BaseModel):
    name: str
    enabled: bool = True
    steps: list[dict] = Field(default_factory=list)


class RunIn(BaseModel):
    matter_id: str


def _def(steps: list[dict]) -> str:
    normalized = []
    for i, step in enumerate(steps):
        item = dict(step)
        item["order"] = int(item.get("order") or i + 1)
        normalized.append(item)
    normalized.sort(key=lambda s: s.get("order", 0))
    return json.dumps({"steps": normalized})


def _out(w: Workflow) -> dict:
    try:
        definition = json.loads(w.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    return {
        "id": w.id,
        "name": w.name,
        "enabled": w.enabled,
        "steps": definition.get("steps") or [],
    }


@router.get("")
def list_workflows(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    rows = db.query(Workflow).filter(Workflow.org_id == actor.org_id).all()
    return {"workflows": [_out(w) for w in rows]}


@router.post("")
def create_workflow(
    body: WorkflowIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    w = Workflow(org_id=actor.org_id, name=body.name, enabled=body.enabled, definition=_def(body.steps))
    db.add(w)
    audit(db, actor.id, actor.org_id, "workflow.create", "workflow")
    db.commit()
    db.refresh(w)
    return {"workflow": _out(w)}


@router.get("/{workflow_id}")
def get_workflow(workflow_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    w = db.get(Workflow, workflow_id)
    if w is None or w.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="workflow not found")
    return {"workflow": _out(w)}


@router.post("/{workflow_id}/run")
def run_workflow(
    workflow_id: str,
    body: RunIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    w = db.get(Workflow, workflow_id)
    if w is None or w.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="workflow not found")
    if not w.enabled:
        raise HTTPException(status_code=400, detail="workflow disabled")
    matter = _get_matter(db, actor, body.matter_id)
    try:
        definition = json.loads(w.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    steps = sorted(definition.get("steps") or [], key=lambda s: int(s.get("order") or 0))
    results: list[dict] = []
    for step in steps:
        kind = str(step.get("kind") or "skill")
        if kind == "tabular_review":
            schema = step.get("schema") or []
            try:
                cols = parse_schema(schema) if schema else [{"key": "finding", "label": "Finding", "type": "text", "prompt": ""}]
            except ReviewSchemaError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            table = ReviewTable(matter_id=matter.id, name=str(step.get("name") or w.name), schema_json=json.dumps(cols))
            db.add(table)
            db.flush()
            rows = run_review(db, table, config=config)
            results.append({"kind": "tabular_review", "table_id": table.id, "rows": rows})
            continue
        slug = str(step.get("skill") or step.get("slug") or "")
        if not slug:
            results.append({"kind": kind, "skipped": True})
            continue
        skill = db.query(Skill).filter(Skill.slug == slug).first()
        try:
            assert_skill_runnable(skill, actor, config)
        except SkillDenied as exc:
            results.append({"kind": "skill", "slug": slug, "denied": str(exc)})
            continue
        results.append({"kind": "skill", "slug": slug, "ok": True})
    run = WorkflowRun(workflow_id=w.id, matter_id=matter.id, status="completed", result_json=json.dumps(results, default=str))
    db.add(run)
    audit(db, actor.id, actor.org_id, "workflow.run", "workflow", w.id)
    db.commit()
    return {"run": {"id": run.id, "status": run.status}, "results": results}
