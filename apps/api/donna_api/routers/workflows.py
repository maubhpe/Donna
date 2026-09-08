from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, require_role, settings_dep
from donna_api.models import ReviewTable, Skill, Workflow, WorkflowRun
from donna_api.review_tables import ReviewSchemaError, parse_schema, run_review_table
from donna_api.routers.matters import _get_matter
from donna_api.skills_exec import SkillDenied, assert_skill_runnable

router = APIRouter(prefix="/workflows", tags=["workflows"])


class WorkflowGraph(BaseModel):
    nodes: list[dict] = Field(default_factory=list)
    edges: list[dict] = Field(default_factory=list)


class WorkflowIn(BaseModel):
    name: str
    enabled: bool = True
    steps: list[dict] = Field(default_factory=list)
    graph: WorkflowGraph | None = None


class WorkflowPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    steps: list[dict] | None = None
    graph: WorkflowGraph | None = None


class RunIn(BaseModel):
    matter_id: str


def _normalize_steps(steps: list[dict]) -> list[dict]:
    normalized = []
    for i, step in enumerate(steps):
        item = dict(step)
        item["order"] = int(item.get("order") or i + 1)
        normalized.append(item)
    normalized.sort(key=lambda s: s.get("order", 0))
    return normalized


def _steps_from_graph(graph: dict | None) -> list[dict]:
    """Derive ordered run steps from a canvas graph (topo by edges, else y/x)."""
    if not graph:
        return []
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    if not nodes:
        return []
    ids = [str(n.get("id")) for n in nodes if n.get("id") is not None]
    by_id = {str(n.get("id")): n for n in nodes if n.get("id") is not None}
    indeg = {i: 0 for i in ids}
    outs: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src in outs and tgt in indeg:
            outs[src].append(tgt)
            indeg[tgt] += 1
    queue = [i for i in ids if indeg[i] == 0]
    ordered: list[str] = []
    while queue:
        # Stable: prefer canvas top-to-bottom, left-to-right among ready nodes.
        queue.sort(
            key=lambda i: (
                float((by_id[i].get("position") or {}).get("y") or 0),
                float((by_id[i].get("position") or {}).get("x") or 0),
                i,
            )
        )
        cur = queue.pop(0)
        ordered.append(cur)
        for nxt in outs[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(ordered) != len(ids):
        # Cycle or orphan edge — fall back to position order.
        ordered = sorted(
            ids,
            key=lambda i: (
                float((by_id[i].get("position") or {}).get("y") or 0),
                float((by_id[i].get("position") or {}).get("x") or 0),
                i,
            ),
        )
    steps: list[dict] = []
    for idx, nid in enumerate(ordered):
        node = by_id[nid]
        data = dict(node.get("data") or {})
        ntype = str(node.get("type") or data.get("kind") or "skills")
        kind = str(data.get("kind") or ntype)
        # Map canvas tile types onto run step kinds.
        if kind in {"skills", "skill"}:
            kind = "skill"
        elif kind == "review":
            kind = "tabular_review" if data.get("schema") else "review"
        elif kind in {"ingest", "research", "draft", "produce"}:
            pass
        step: dict = {
            "order": idx + 1,
            "kind": kind,
            "name": str(data.get("label") or data.get("name") or kind),
            "node_id": nid,
        }
        for key in ("skill", "slug", "worker_type", "prompt", "schema"):
            if data.get(key) is not None:
                step[key] = data[key]
        if kind == "skill" and not step.get("skill") and step.get("slug"):
            step["skill"] = step["slug"]
        steps.append(step)
    return steps


def _def(steps: list[dict], graph: dict | None = None) -> str:
    payload: dict = {"steps": _normalize_steps(steps)}
    if graph is not None:
        payload["graph"] = {
            "nodes": list(graph.get("nodes") or []),
            "edges": list(graph.get("edges") or []),
        }
        if not payload["steps"] and payload["graph"]["nodes"]:
            payload["steps"] = _normalize_steps(_steps_from_graph(payload["graph"]))
    return json.dumps(payload)


def _out(w: Workflow) -> dict:
    try:
        definition = json.loads(w.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    graph = definition.get("graph")
    if not isinstance(graph, dict):
        graph = None
    return {
        "id": w.id,
        "name": w.name,
        "enabled": w.enabled,
        "description": w.description or "",
        "steps": definition.get("steps") or [],
        "graph": graph,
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
    graph = body.graph.model_dump() if body.graph is not None else None
    steps = list(body.steps or [])
    if graph and not steps:
        steps = _steps_from_graph(graph)
    w = Workflow(
        org_id=actor.org_id,
        name=body.name.strip() or "Untitled workflow",
        enabled=body.enabled,
        definition=_def(steps, graph),
    )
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


@router.patch("/{workflow_id}")
def patch_workflow(
    workflow_id: str,
    body: WorkflowPatch,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    w = db.get(Workflow, workflow_id)
    if w is None or w.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="workflow not found")
    try:
        definition = json.loads(w.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    if body.name is not None:
        name = body.name.strip() or w.name
        w.name = name
    if body.enabled is not None:
        w.enabled = body.enabled
    steps = definition.get("steps") or []
    graph = definition.get("graph") if isinstance(definition.get("graph"), dict) else None
    if body.steps is not None:
        steps = body.steps
    if body.graph is not None:
        graph = body.graph.model_dump()
        if body.steps is None:
            steps = _steps_from_graph(graph)
    w.definition = _def(list(steps or []), graph)
    audit(db, actor.id, actor.org_id, "workflow.patch", "workflow", w.id)
    db.commit()
    db.refresh(w)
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
    if not steps and isinstance(definition.get("graph"), dict):
        steps = _steps_from_graph(definition.get("graph"))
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
            rows = run_review_table(db, table)
            results.append({"kind": "tabular_review", "table_id": table.id, "rows": rows})
            continue
        slug = str(step.get("skill") or step.get("slug") or "")
        if kind in {"skill", "skills"} and slug:
            skill = db.query(Skill).filter(Skill.slug == slug).first()
            try:
                assert_skill_runnable(skill, actor, config)
            except SkillDenied as exc:
                results.append({"kind": "skill", "slug": slug, "denied": str(exc)})
                continue
            results.append({"kind": "skill", "slug": slug, "ok": True})
            continue
        # Non-skill building blocks (Tools / Files / Libraries / Matters / Agent): record as ok stubs.
        results.append(
            {
                "kind": kind,
                "name": step.get("name"),
                "worker_type": step.get("worker_type"),
                "ok": True,
            }
        )
    run = WorkflowRun(workflow_id=w.id, matter_id=matter.id, status="completed", result_json=json.dumps(results, default=str))
    db.add(run)
    audit(db, actor.id, actor.org_id, "workflow.run", "workflow", w.id)
    db.commit()
    return {"run": {"id": run.id, "status": run.status}, "results": results}
