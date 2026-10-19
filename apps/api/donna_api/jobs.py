"""Queued job runner shared by the API and the worker process.

ARQ on in-cluster Redis is preferred when the `arq` package is importable.
If it is missing, the existing in-process / DB drain path remains so the API
still imports. Jobs reuse allowlist-gated clients (retrieve, vault sandbox,
inference, object store). They must not open their own sockets.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from donna_api.models import AgentRun, AgentTask, ReviewTable, Skill, Workflow, WorkflowRun
from donna_api.orchestrate import run_specialist
from donna_api.runtime import cfg

log = logging.getLogger("donna.jobs")

JOB_AGENT_RUN = "process_agent_run"
JOB_AGENT_TASK = "process_agent_task"
JOB_WORKFLOW_RUN = "process_workflow_run"
JOB_DRAIN = "drain_queued"


def arq_available() -> bool:
    try:
        import arq  # noqa: F401
    except ImportError:
        return False
    return True



def _claim_queued(db: Session, model, row_id: str) -> bool:
    n = db.query(model).filter(model.id == row_id, model.status == "queued").update({"status": "running"})
    db.commit()
    return n == 1


def _session():
    from donna_api.db import ensure_ready, session_factory

    ensure_ready()
    return session_factory()()


def process_agent_run(run_id: str, config: dict | None = None) -> dict[str, Any]:
    """Execute one queued AgentRun via orchestrate (vault/retrieve/inference)."""
    config = config or cfg()
    db = _session()
    try:
        if not _claim_queued(db, AgentRun, run_id):
            run = db.get(AgentRun, run_id)
            status = run.status if run is not None else "missing"
            if run is None:
                return {"ok": False, "error": "missing", "run_id": run_id}
            return {"ok": True, "skipped": True, "status": status, "run_id": run_id}
        run = db.get(AgentRun, run_id)
        return _run_one_agent_run(db, config, run, claimed=True)
    finally:
        db.close()


def process_agent_task(task_id: str, config: dict | None = None) -> dict[str, Any]:
    """Execute one queued AgentTask via specialist workers (closed tools)."""
    from donna_api.workers import WorkerDenied, execute_specialist_turn

    config = config or cfg()
    db = _session()
    try:
        task = db.get(AgentTask, task_id)
        if task is not None and task.status in {"awaiting_approval", "planned", "rejected", "cancelled"}:
            return {"ok": True, "skipped": True, "status": task.status, "task_id": task_id}
        if not _claim_queued(db, AgentTask, task_id):
            task = db.get(AgentTask, task_id)
            if task is None:
                return {"ok": False, "error": "missing", "task_id": task_id}
            return {"ok": True, "skipped": True, "status": task.status, "task_id": task_id}
        task = db.get(AgentTask, task_id)
        try:
            result, _events = execute_specialist_turn(db, config, task)
            db.commit()
            return {"ok": True, "task_id": task_id, "status": task.status, "result": result}
        except WorkerDenied as exc:
            task.status = "failed"
            task.result_json = str(exc)[:400]
            db.commit()
            return {"ok": False, "task_id": task_id, "error": str(exc)}
        except Exception as exc:
            task.status = "failed"
            task.result_json = str(exc)[:400]
            log.warning("task %s failed: %s", task_id, exc)
            db.commit()
            return {"ok": False, "task_id": task_id, "error": str(exc)[:400]}
    finally:
        db.close()


def process_workflow_run(run_id: str, config: dict | None = None) -> dict[str, Any]:
    """Execute one queued WorkflowRun using the same skill/review clients as the API."""
    config = config or cfg()
    db = _session()
    run = None
    try:
        run = db.get(WorkflowRun, run_id)
        if run is None:
            return {"ok": False, "error": "missing", "run_id": run_id}
        if not _claim_queued(db, WorkflowRun, run_id):
            run = db.get(WorkflowRun, run_id)
            if run is None:
                return {"ok": False, "error": "missing", "run_id": run_id}
            return {"ok": True, "skipped": True, "status": run.status, "run_id": run_id}
        run = db.get(WorkflowRun, run_id)
        try:
            payload = json.loads(run.result_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        workflow = db.get(Workflow, run.workflow_id)
        if workflow is None:
            run.status = "failed"
            run.result_json = "workflow missing"
            db.commit()
            return {"ok": False, "error": "workflow missing", "run_id": run_id}
        from donna_api.models import Matter, User

        matter = db.get(Matter, run.matter_id)
        actor = None
        actor_id = str(payload.get("actor_id") or "")
        if actor_id:
            actor = db.get(User, actor_id)
        if matter is None:
            run.status = "failed"
            run.result_json = "matter missing"
            db.commit()
            return {"ok": False, "error": "matter missing", "run_id": run_id}
        # Use Library choices made when the run was queued (see queue_workflow_run).
        library_keys = _payload_library_keys(payload)
        from donna_api.workflow_stages import mark_problems

        results = mark_problems(
            execute_workflow_steps(db, config, workflow, matter, actor, actor_id=actor_id, library_keys=library_keys)
        )
        run.status = "completed"
        run.result_json = json.dumps(results, default=str)
        db.commit()
        from donna_api.workflow_stages import HEAD_PROBLEMS, run_heading, run_reply

        return {
            "ok": True,
            "run_id": run_id,
            "results": results,
            # Some stage failed → the reply heading says "finished with problems".
            "problems": run_heading(results) == HEAD_PROBLEMS,
            "reply": run_reply(workflow.name, run.status, results),
        }
    except Exception as exc:
        try:
            if run is not None:
                run.status = "failed"
                run.result_json = str(exc)[:400]
                db.commit()
        except Exception:
            db.rollback()
        log.warning("workflow run %s failed: %s", run_id, exc)
        return {"ok": False, "run_id": run_id, "error": str(exc)[:400]}
    finally:
        db.close()


def _payload_library_keys(payload: dict) -> list[str]:
    from donna_api.library_context import normalize_library_keys

    raw = payload.get("library_keys") or []
    if isinstance(raw, str):
        raw = [raw]
    keys, _ids = normalize_library_keys(
        str(payload.get("library_key") or ""), library_keys=[str(k) for k in raw if k is not None]
    )
    return keys


def queue_workflow_run(
    db: Session,
    workflow: Workflow,
    matter_id: str,
    *,
    actor_id: str,
    library_keys: list[str] | None = None,
) -> WorkflowRun:
    """Create a queued WorkflowRun that carries who started it and the Use Library choices.

    The worker reads this payload when it claims the run, so background Research reads
    the chosen Libraries as well as the Matter Files (same as the API run).
    """
    from donna_api.library_context import normalize_library_keys

    keys, _ids = normalize_library_keys(library_keys=list(library_keys or []))
    run = WorkflowRun(
        workflow_id=workflow.id,
        matter_id=matter_id,
        status="queued",
        result_json=json.dumps({"actor_id": actor_id, "library_keys": keys}),
    )
    db.add(run)
    db.flush()
    return run


def execute_workflow_steps(
    db: Session,
    config: dict,
    workflow: Workflow,
    matter: Any,
    actor: Any,
    *,
    actor_id: str = "",
    library_keys: list[str] | None = None,
) -> list[dict]:
    from donna_api.review_tables import ReviewSchemaError, parse_schema, run_review_table
    from donna_api.routers.workflows import _normalize_skill_binds, _normalize_tool_binds
    from donna_api.skills_exec import SkillDenied, assert_skill_runnable
    from donna_api.workflow_stages import MODEL_STAGE_KINDS, run_model_stage, stage_note

    try:
        definition = json.loads(workflow.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    steps = sorted(definition.get("steps") or [], key=lambda s: int(s.get("order") or 0))
    if not steps and isinstance(definition.get("graph"), dict):
        from donna_api.routers.workflows import _steps_from_graph

        steps = _steps_from_graph(definition.get("graph"))
    results: list[dict] = []
    notes: list[str] = []
    for step in steps:
        kind = str(step.get("kind") or "skill")
        instructions = str(step.get("instructions") or "").strip()[:4000]
        if kind == "review" and not step.get("schema") and instructions:
            # Screen-built Review stage: its instructions are the review-table question.
            kind = "tabular_review"
        if kind == "tabular_review":
            schema = step.get("schema") or []
            try:
                cols = (
                    parse_schema(schema)
                    if schema
                    else [{"key": "finding", "label": "Finding", "type": "text", "prompt": instructions}]
                )
            except ReviewSchemaError as exc:
                results.append({"kind": "tabular_review", "error": str(exc)})
                continue
            table = ReviewTable(
                matter_id=matter.id, name=str(step.get("name") or workflow.name), schema_json=json.dumps(cols)
            )
            db.add(table)
            db.flush()
            rows = run_review_table(db, table, config)
            results.append(
                {"kind": "tabular_review", "table_id": table.id, "rows": rows, "instructions": instructions}
            )
            continue
        if kind in MODEL_STAGE_KINDS:
            # 0.5.5: same stage executor as the API run, honouring the stage's Tool / Skill binds.
            skills = _normalize_skill_binds(step.get("skills"))
            if step.get("skill"):
                skills = _normalize_skill_binds([*skills, step["skill"]])
            row = run_model_stage(
                db,
                config,
                matter=matter,
                org_id=workflow.org_id,
                actor=actor,
                actor_id=actor_id or str(getattr(actor, "id", "") or ""),
                workflow_name=workflow.name,
                step=step,
                tools=_normalize_tool_binds(step.get("tools")),
                skills=skills,
                instructions=instructions,
                notes=notes,
                library_keys=library_keys,
            )
            note = stage_note(row)
            if note:
                notes.append(note)
            results.append(row)
            continue
        slug = str(step.get("skill") or step.get("slug") or "")
        if not slug:
            # Record-only stage (Ingest, record-only Review): check its picked Skills like the
            # API run does, so a refused pick is reported (and flips the heading) here too.
            refused: list[str] = []
            for bound in _normalize_skill_binds(step.get("skills")):
                bound_skill = db.query(Skill).filter(Skill.slug == bound).first()
                try:
                    assert_skill_runnable(bound_skill, actor, config)
                except SkillDenied:
                    refused.append((getattr(bound_skill, "name", "") or bound) if bound_skill is not None else bound)
            row: dict = {"kind": kind, "name": step.get("name"), "skipped": True, "instructions": instructions}
            if refused:
                row["skills_refused"] = refused
            results.append(row)
            continue
        skill = db.query(Skill).filter(Skill.slug == slug).first()
        try:
            assert_skill_runnable(skill, actor, config)
        except SkillDenied as exc:
            results.append({"kind": "skill", "slug": slug, "denied": str(exc)})
            continue
        results.append({"kind": "skill", "slug": slug, "ok": True, "instructions": instructions})
    return results


def _payload(run: AgentRun) -> dict:
    try:
        data = json.loads(run.payload_json or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _run_one_agent_run(db: Session, config: dict, run: AgentRun, claimed: bool = False) -> dict[str, Any]:
    if not claimed:
        if not _claim_queued(db, AgentRun, run.id):
            return {"ok": True, "skipped": True, "status": run.status, "run_id": run.id}
        db.refresh(run)
    try:
        payload = _payload(run)
        if run.kind in {"specialist", "worker"}:
            note = run_specialist(
                db,
                config,
                matter_id=run.matter_id,
                org_id=str(payload.get("org_id") or ""),
                actor_id=str(payload.get("actor_id") or ""),
                worker_type=str(payload.get("worker_type") or "retriever"),
                query=str(payload.get("query") or payload.get("text") or run.summary or ""),
                parent_run_id=getattr(run, "parent_id", None),
                conversation_id=run.conversation_id,
            )
            run.result_json = json.dumps(note)
            run.status = "completed" if note.get("status") == "completed" else str(note.get("status") or "completed")
        else:
            run.status = "completed"
        n_status = run.status
        db.commit()
        return {"ok": True, "run_id": run.id, "status": n_status}
    except Exception as exc:
        run.status = "failed"
        run.result_json = str(exc)[:400]
        log.warning("run %s failed", run.id)
        db.commit()
        return {"ok": False, "run_id": run.id, "error": str(exc)[:400]}


def drain_queued_runs(db: Session, config: dict | None = None, limit: int = 8) -> int:
    """DB fallback used when arq is not installed (or Redis enqueue failed)."""
    config = config or cfg()
    n = 0
    queued = (
        db.query(AgentRun)
        .filter(AgentRun.status == "queued", AgentRun.kind.in_(["specialist", "worker", "workflow"]))
        .limit(limit)
        .all()
    )
    for run in queued:
        _run_one_agent_run(db, config, run)
        n += 1
    n += drain_queued_tasks(db, config, limit=limit)
    n += drain_queued_workflows(db, config, limit=limit)
    return n


def drain_queued_tasks(db: Session, config: dict | None = None, limit: int = 8) -> int:
    from donna_api.workers import WorkerDenied, execute_specialist_turn

    config = config or cfg()
    n = 0
    queued = db.query(AgentTask).filter(AgentTask.status == "queued").limit(limit).all()  # awaiting_approval stays put
    for task in queued:
        if not _claim_queued(db, AgentTask, task.id):
            continue
        db.refresh(task)
        try:
            execute_specialist_turn(db, config, task)
            n += 1
        except WorkerDenied as exc:
            task.status = "failed"
            task.result_json = str(exc)[:400]
        except Exception as exc:
            task.status = "failed"
            task.result_json = str(exc)[:400]
            log.warning("task %s failed", task.id)
        db.commit()
    return n


def drain_queued_workflows(db: Session, config: dict | None = None, limit: int = 8) -> int:
    config = config or cfg()
    n = 0
    rows = db.query(WorkflowRun).filter(WorkflowRun.status == "queued").limit(limit).all()
    ids = [row.id for row in rows]
    for row in rows:
        db.expunge(row)
    for run_id in ids:
        result = process_workflow_run(run_id, config)
        if result.get("ok") and not result.get("skipped"):
            n += 1
    return n


def enqueue(job_name: str, *args: Any) -> bool:
    """Enqueue onto in-cluster Redis. False means caller should keep the DB-queued row."""
    if not arq_available():
        return False
    try:
        import asyncio
        from concurrent.futures import ThreadPoolExecutor

        from arq import create_pool

        from donna_api.arq_worker import redis_settings_from_config
    except ImportError:
        return False

    async def _submit() -> bool:
        settings = redis_settings_from_config()
        redis = await create_pool(settings)
        try:
            job = await redis.enqueue_job(job_name, *args)
            return job is not None
        finally:
            await redis.close(close_connection_pool=True)

    def _run() -> bool:
        return bool(asyncio.run(_submit()))

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            return bool(pool.submit(_run).result(timeout=8))
    except Exception as exc:
        log.warning("arq enqueue failed (%s); leaving DB-queued row", exc)
        return False


def enqueue_agent_run(run_id: str) -> bool:
    return enqueue(JOB_AGENT_RUN, run_id)


def enqueue_agent_task(task_id: str) -> bool:
    return enqueue(JOB_AGENT_TASK, task_id)


def enqueue_workflow_run(run_id: str) -> bool:
    return enqueue(JOB_WORKFLOW_RUN, run_id)
