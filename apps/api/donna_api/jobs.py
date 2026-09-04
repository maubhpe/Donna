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
JOB_ASSISTANT_RUN = "process_assistant_run"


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




def process_assistant_run(run_id: str, config: dict | None = None) -> dict[str, Any]:
    """Execute an approved plan via the Cos LangGraph workforce (parallel + challenger)."""
    from donna_api.graph_runtime import run_workforce_for_plan
    from donna_api.models import Agent
    from donna_api.orchestrate import (
        STATUS_COMPLETED,
        STATUS_RUNNING,
        plan_from_run,
        tasks_for_run,
    )

    config = config or cfg()
    db = _session()
    try:
        run = db.get(AgentRun, run_id)
        if run is None:
            return {"ok": False, "error": "missing", "run_id": run_id}
        if run.kind != "plan":
            return {"ok": True, "skipped": True, "status": run.status, "run_id": run_id}
        if run.status in {"rejected", "cancelled", "completed"}:
            return {"ok": True, "skipped": True, "status": run.status, "run_id": run_id}
        run.status = STATUS_RUNNING
        tasks = tasks_for_run(db, run)
        for task in tasks:
            if task.status in {"queued", "approved"}:
                task.status = "running"
        db.commit()
        payload = _payload(run)
        plan = plan_from_run(run, tasks)
        cos = db.get(Agent, run.agent_id) if run.agent_id else None
        if cos is None:
            cos = (
                db.query(Agent)
                .filter(
                    Agent.org_id == str(payload.get("org_id") or ""),
                    Agent.kind == "chief_of_staff",
                )
                .first()
            )
        if cos is None:
            run.status = "failed"
            run.result_json = "Chief of Staff is not configured"
            db.commit()
            return {"ok": False, "run_id": run_id, "error": "no cos"}
        text, events, _notes = run_workforce_for_plan(
            db,
            config,
            matter_id=run.matter_id,
            org_id=str(payload.get("org_id") or ""),
            actor_id=str(payload.get("actor_id") or ""),
            run_id=run.id,
            query=str(payload.get("query") or ""),
            plan=plan,
            agent=cos,
            approved=True,
            library_on=bool(payload.get("library_on")),
        )
        for task in tasks_for_run(db, run):
            if task.status in {"queued", "running", "approved"}:
                task.status = "completed"
                task.result_json = json.dumps({"workforce": True, "text": (text or "")[:4000]})
        run.status = STATUS_COMPLETED
        run.result_json = (text or "")[:4000]
        db.commit()
        return {"ok": True, "run_id": run_id, "status": run.status, "events": len(events)}
    except Exception as exc:
        try:
            run = db.get(AgentRun, run_id)
            if run is not None:
                run.status = "failed"
                run.result_json = str(exc)[:400]
                db.commit()
        except Exception:
            db.rollback()
        log.warning("assistant run %s failed: %s", run_id, exc)
        return {"ok": False, "run_id": run_id, "error": str(exc)[:400]}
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
        results = execute_workflow_steps(db, config, workflow, matter, actor)
        run.status = "completed"
        run.result_json = json.dumps(results, default=str)
        db.commit()
        return {"ok": True, "run_id": run_id, "results": results}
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


def execute_workflow_steps(db: Session, config: dict, workflow: Workflow, matter: Any, actor: Any) -> list[dict]:
    from donna_api.review_tables import ReviewSchemaError, parse_schema, run_review
    from donna_api.skills_exec import SkillDenied, assert_skill_runnable

    try:
        definition = json.loads(workflow.definition or "{}")
    except json.JSONDecodeError:
        definition = {"steps": []}
    steps = sorted(definition.get("steps") or [], key=lambda s: int(s.get("order") or 0))
    results: list[dict] = []
    for step in steps:
        kind = str(step.get("kind") or "skill")
        if kind == "tabular_review":
            schema = step.get("schema") or []
            try:
                cols = (
                    parse_schema(schema)
                    if schema
                    else [{"key": "finding", "label": "Finding", "type": "text", "prompt": ""}]
                )
            except ReviewSchemaError as exc:
                results.append({"kind": "tabular_review", "error": str(exc)})
                continue
            table = ReviewTable(
                matter_id=matter.id, name=str(step.get("name") or workflow.name), schema_json=json.dumps(cols)
            )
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


def enqueue_assistant_run(run_id: str) -> bool:
    return enqueue(JOB_ASSISTANT_RUN, run_id)
