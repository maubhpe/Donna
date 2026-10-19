from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deletes import purge_workflow
from donna_api.deps import Actor, get_actor, require_role, settings_dep
from donna_api.models import ReviewTable, Skill, Workflow, WorkflowRun
from donna_api.review_tables import ReviewSchemaError, parse_schema, run_review_table
from donna_api.routers.matters import _get_matter
from donna_api.skills_exec import SkillDenied, assert_skill_runnable
from donna_api.workflow_stages import (
    HEAD_PROBLEMS,
    MODEL_STAGE_KINDS,
    mark_problems,
    plain_text,
    run_heading,
    run_model_stage,
    run_reply,
    stage_note,
)
from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS, resolve_tool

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
    # Libraries chosen for this run (Legal Assistant "Use Library"); Research may read them.
    library_keys: list[str] = Field(default_factory=list)
    # Queue the run for the background worker instead of running it now. The Use Library
    # choices above travel with the queued run.
    background: bool = False


# Per-stage ad-hoc instructions are stored on the canvas node / step (JSON definition).
INSTRUCTIONS_MAX = 4000


def _clean_instructions(raw) -> str:
    if raw is None:
        return ""
    return str(raw).strip()[:INSTRUCTIONS_MAX]


# Allowed canvas stage kinds (TU6: add/remove/rename; binds still sanitized).
STAGE_KINDS = frozenset({"ingest", "research", "draft", "review", "produce"})


def _normalize_bind_list(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        name = str(item or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def _normalize_tool_binds(raw) -> list[str]:
    """Keep only closed canonical tools (TU1 recognition); drop forbidden/unknown."""
    out: list[str] = []
    seen: set[str] = set()
    for name in _normalize_bind_list(raw):
        if name in FORBIDDEN_TOOLS:
            continue
        canon = resolve_tool(name)
        if canon in FORBIDDEN_TOOLS or canon not in CLOSED_TOOLS:
            continue
        if canon in seen:
            continue
        seen.add(canon)
        out.append(canon)
    return out


def _normalize_skill_binds(raw) -> list[str]:
    return _normalize_bind_list(raw)


def _normalize_steps(steps: list[dict]) -> list[dict]:
    normalized = []
    for i, step in enumerate(steps):
        item = dict(step)
        item["order"] = int(item.get("order") or i + 1)
        tools = _normalize_tool_binds(item.get("tools"))
        skills = _normalize_skill_binds(item.get("skills"))
        if item.get("skill"):
            skills = _normalize_skill_binds([*skills, item["skill"]])
        elif item.get("slug"):
            skills = _normalize_skill_binds([*skills, item["slug"]])
        item["tools"] = tools
        item["skills"] = skills
        item["instructions"] = _clean_instructions(item.get("instructions"))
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
            # A screen-built Review stage has no schema; its instructions become the
            # review-table question. Neither → record-only as before.
            has_question = data.get("schema") or _clean_instructions(data.get("instructions"))
            kind = "tabular_review" if has_question else "review"
        elif kind in STAGE_KINDS:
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
        tools = _normalize_tool_binds(data.get("tools"))
        skills = _normalize_skill_binds(data.get("skills"))
        # Back-compat: single skill/slug field counts as a skill bind.
        if step.get("skill"):
            skills = _normalize_skill_binds([*skills, step["skill"]])
        elif step.get("slug"):
            skills = _normalize_skill_binds([*skills, step["slug"]])
        step["tools"] = tools
        step["skills"] = skills
        step["instructions"] = _clean_instructions(data.get("instructions"))
        if kind == "skill" and not step.get("skill") and skills:
            step["skill"] = skills[0]
        if kind == "skill" and not step.get("skill") and step.get("slug"):
            step["skill"] = step["slug"]
        steps.append(step)
    return steps


def _sanitize_graph(graph: dict | None) -> dict | None:
    """Persist closed-tool / skill binds on each node (TU5)."""
    if graph is None:
        return None
    nodes = []
    for node in list(graph.get("nodes") or []):
        item = dict(node)
        data = dict(item.get("data") or {})
        data["tools"] = _normalize_tool_binds(data.get("tools"))
        data["skills"] = _normalize_skill_binds(data.get("skills"))
        data["instructions"] = _clean_instructions(data.get("instructions"))
        item["data"] = data
        nodes.append(item)
    return {"nodes": nodes, "edges": list(graph.get("edges") or [])}


def _def(steps: list[dict], graph: dict | None = None) -> str:
    clean_graph = _sanitize_graph(graph)
    payload: dict = {"steps": _normalize_steps(steps)}
    if clean_graph is not None:
        payload["graph"] = clean_graph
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


@router.delete("/{workflow_id}")
def delete_workflow(
    workflow_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(require_role("lawyer")),
) -> dict:
    """Delete one Workflow and its run records. Matter Files, Outputs and Review Tables stay."""
    w = db.get(Workflow, workflow_id)
    if w is None or w.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="workflow not found")
    removed = purge_workflow(db, w)
    audit(db, actor.id, actor.org_id, "workflow.delete", "workflow", workflow_id)
    db.commit()
    return {"ok": True, "deleted_runs": removed}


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
    if body.background:
        from donna_api.jobs import enqueue_workflow_run, queue_workflow_run

        queued = queue_workflow_run(
            db, w, matter.id, actor_id=actor.id, library_keys=list(body.library_keys or [])
        )
        audit(db, actor.id, actor.org_id, "workflow.queue", "workflow", w.id)
        db.commit()
        enqueue_workflow_run(queued.id)  # False → the DB drain picks the queued row up
        return {
            "run": {"id": queued.id, "status": "queued"},
            "results": [],
            "reply": f"Workflow **{plain_text(w.name)}** has started. Each stage will report when it finishes.",
        }
    try:
        definition = json.loads(w.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    steps = sorted(definition.get("steps") or [], key=lambda s: int(s.get("order") or 0))
    if not steps and isinstance(definition.get("graph"), dict):
        steps = _steps_from_graph(definition.get("graph"))
    results: list[dict] = []
    notes: list[str] = []
    for step in steps:
        kind = str(step.get("kind") or "skill")
        instructions = _clean_instructions(step.get("instructions"))
        if kind == "review" and not step.get("schema") and instructions:
            # Saved before 0.5.4 T1c as record-only: run it as a review table on the instructions.
            kind = "tabular_review"
        tools = _normalize_tool_binds(step.get("tools"))
        skills = _normalize_skill_binds(step.get("skills"))
        if step.get("skill"):
            skills = _normalize_skill_binds([*skills, step["skill"]])
        elif step.get("slug"):
            skills = _normalize_skill_binds([*skills, step["slug"]])

        if kind == "tabular_review":
            schema = step.get("schema") or []
            try:
                cols = (
                    parse_schema(schema)
                    if schema
                    else [{"key": "finding", "label": "Finding", "type": "text", "prompt": instructions}]
                )
            except ReviewSchemaError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            table = ReviewTable(matter_id=matter.id, name=str(step.get("name") or w.name), schema_json=json.dumps(cols))
            db.add(table)
            db.flush()
            rows = run_review_table(db, table)
            results.append(
                {
                    "kind": "tabular_review",
                    "table_id": table.id,
                    "rows": rows,
                    "tools": tools,
                    "skills": skills,
                    "instructions": instructions,
                }
            )
            continue

        if kind in MODEL_STAGE_KINDS:
            # 0.5.5: Research / Draft / Produce run on the local model with their
            # instructions + picked Tool / Skill (shared with the worker).
            row = run_model_stage(
                db,
                config,
                matter=matter,
                org_id=actor.org_id,
                actor=actor,
                actor_id=actor.id,
                workflow_name=w.name,
                step=step,
                tools=tools,
                skills=skills,
                instructions=instructions,
                notes=notes,
                library_keys=list(body.library_keys or []),
            )
            note = stage_note(row)
            if note:
                notes.append(note)
            results.append(row)
            continue

        skill_results: list[dict] = []
        skills_refused: list[str] = []
        for slug in skills:
            skill = db.query(Skill).filter(Skill.slug == slug).first()
            try:
                assert_skill_runnable(skill, actor, config)
            except SkillDenied as exc:
                skill_results.append({"slug": slug, "denied": str(exc)})
                skills_refused.append((getattr(skill, "name", "") or slug) if skill is not None else slug)
                continue
            skill_results.append({"slug": slug, "ok": True})

        if kind in {"skill", "skills"} and skills and not tools:
            # Pure skill step (legacy single-skill tiles).
            for sr in skill_results:
                row = {"kind": "skill", **sr, "instructions": instructions}
                results.append(row)
            continue

        # Stage tiles (ingest/research/draft/review/produce) and other stubs:
        # record binds so run consumers see which tools/skills the lawyer attached.
        results.append(
            {
                "kind": kind,
                "name": step.get("name"),
                "worker_type": step.get("worker_type"),
                "tools": tools,
                "skills": skills,
                "instructions": instructions,
                "skill_results": skill_results,
                "skills_refused": skills_refused,
                "ok": True,
            }
        )
    mark_problems(results)
    run = WorkflowRun(workflow_id=w.id, matter_id=matter.id, status="completed", result_json=json.dumps(results, default=str))
    db.add(run)
    audit(db, actor.id, actor.org_id, "workflow.run", "workflow", w.id)
    db.commit()
    return {
        # `problems`: some stage failed (reply heading says "finished with problems").
        "run": {"id": run.id, "status": run.status, "problems": run_heading(results) == HEAD_PROBLEMS},
        "results": results,
        "reply": run_reply(w.name, run.status, results),
    }
