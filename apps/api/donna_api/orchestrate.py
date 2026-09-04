"""Chief of Staff coordinates specialist workers. User never chats a specialist directly."""

from __future__ import annotations

from collections.abc import Iterator
import json

from sqlalchemy.orm import Session

from donna_api.llm import complete_chat, provider_pair, stream_chat
from donna_api.usage import estimate_tokens, record_usage, resolve_group_id
from donna_api.models import Agent, AgentRun, AgentTask, Output, Provider
from donna_api.sandbox import Sandbox
from donna_harness.plan import (
    Plan,
    PlanStep,
    assert_plan_tools_allowed,
    default_tools_for,
    plan_for_assistant,
)
from donna_harness.policy import ToolDenied
from donna_shared.egress import EgressDenied
from donna_shared.inference import InferenceNotConfigured


SPECIALIST_INSTRUCTIONS = {
    "retriever": "Retrieve cited vault passages. Use only closed vault tools.",
    "reviewer": "Review documents against the request. Use only closed read/search tools.",
    "challenger": "Attack assumptions, demand citations, reject unverified claims before counsel sees the draft.",
    "drafter": "Draft a deliverable from retrieved context. Write outputs only, never original files.",
    "tabular_extractor": "Extract structured answers per document with citations. Return not found when unsupported.",
    "researcher": "Additional matter research. Web search stays off. Vault only.",
}

STATUS_AWAITING = "awaiting_approval"
STATUS_PLANNED = "planned"
STATUS_QUEUED = "queued"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"
STATUS_CANCELLED = "cancelled"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"

_HOLD_STATUSES = {STATUS_AWAITING, STATUS_PLANNED}
_CANCELABLE = {STATUS_AWAITING, STATUS_PLANNED, STATUS_QUEUED}

_STEP_LABELS = {
    "retriever": "Retrieve sources",
    "reviewer": "Review",
    "challenger": "Challenge",
    "drafter": "Draft",
    "tabular_extractor": "Extract table",
    "researcher": "Research",
}


def _step_label(worker_type: str) -> str:
    key = (worker_type or "").strip().lower()
    if key in _STEP_LABELS:
        return _STEP_LABELS[key]
    return (worker_type or "Step").replace("_", " ").strip().title() or "Step"



def available_workers(db: Session, org_id: str) -> dict[str, Agent]:
    rows = (
        db.query(Agent)
        .filter(
            Agent.org_id == org_id,
            Agent.kind == "worker",
            Agent.enabled.is_(True),
            Agent.idle.is_(False),
        )
        .all()
    )
    return {a.worker_type: a for a in rows if a.worker_type}


def make_plan(db: Session, org_id: str, text: str, config: dict, llm_json: str = "") -> Plan:
    """Live Assistant planner — never uses keyword plan_turn."""
    avail = set(available_workers(db, org_id))
    return plan_for_assistant(text, avail, llm_json=llm_json)


def _format_hits(hits: list[dict]) -> str:
    lines = []
    for i, h in enumerate(hits, start=1):
        lines.append(f"[{i}] {h.get('filename')} {h.get('locator')}: {h.get('quote')}")
    return "\n".join(lines)


def _loads(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _worker_types():
    from donna_api.workers import WORKER_TYPES

    return WORKER_TYPES


class PlanDenied(RuntimeError):
    """Plan or approve refused. Tools are never added to the sandbox."""

    def __init__(self, message: str, status_code: int = 403):
        super().__init__(message)
        self.status_code = status_code


def plan_from_request(
    db: Session,
    org_id: str,
    text: str,
    config: dict,
    *,
    assign: list[str] | None = None,
    steps: list[dict] | None = None,
    llm_json: str = "",
) -> Plan:
    """Build a structured CoS plan. Forbidden tools raise PlanDenied; they are not added."""
    known = set(_worker_types())
    avail = available_workers(db, org_id)
    if steps:
        built: list[PlanStep] = []
        workers: list[str] = []
        for i, item in enumerate(steps):
            row = item or {}
            w = str(row.get("worker_type") or row.get("worker") or "").strip().lower()
            if w not in known:
                raise PlanDenied(f"unknown worker type: {w}", status_code=400)
            if w not in avail:
                raise PlanDenied(f"no worker for type {w}", status_code=400)
            raw_tools = row.get("tools")
            try:
                tools = (
                    assert_plan_tools_allowed([str(t) for t in raw_tools])
                    if raw_tools
                    else default_tools_for(w)
                )
            except ToolDenied as exc:
                raise PlanDenied(str(exc), status_code=403) from exc
            built.append(
                PlanStep(
                    worker_type=w,
                    instruction=str(row.get("instruction") or text or ""),
                    tools=tools or default_tools_for(w),
                    order=i,
                )
            )
            if w not in workers:
                workers.append(w)
        return Plan(workers=workers, rationale="explicit plan steps", steps=built)

    if assign:
        wanted = [a.strip().lower() for a in assign if str(a).strip()]
        unknown = [w for w in wanted if w not in known]
        if unknown:
            raise PlanDenied(f"unknown worker type: {unknown[0]}", status_code=400)
        workers = [w for w in wanted if w in avail]
        return Plan(
            workers=workers,
            rationale="assigned specialists (closed tools only)",
            steps=[
                PlanStep(
                    worker_type=w,
                    instruction=text or "",
                    tools=default_tools_for(w),
                    order=i,
                )
                for i, w in enumerate(workers)
            ],
        )

    try:
        plan = make_plan(db, org_id, text, config, llm_json=llm_json)
    except ToolDenied as exc:
        raise PlanDenied(str(exc), status_code=403) from exc
    if not plan.steps and plan.workers:
        plan.steps = [
            PlanStep(
                worker_type=w,
                instruction=text or "",
                tools=default_tools_for(w),
                order=i,
            )
            for i, w in enumerate(plan.workers)
        ]
    for step in plan.steps:
        try:
            step.tools = assert_plan_tools_allowed(step.tools) or default_tools_for(step.worker_type)
        except ToolDenied as exc:
            raise PlanDenied(str(exc), status_code=403) from exc
    return plan


def persist_plan(
    db: Session,
    *,
    matter_id: str,
    org_id: str,
    actor_id: str,
    conversation_id: str | None,
    agent_id: str | None,
    query: str,
    plan: Plan,
    library_on: bool = False,
) -> tuple[AgentRun, list[AgentTask]]:
    """Store a matter-scoped plan as awaiting_approval rows. Does not run tools."""
    known = set(_worker_types())
    for step in plan.steps:
        if step.worker_type not in known:
            raise PlanDenied(f"unknown worker type: {step.worker_type}", status_code=400)
        try:
            step.tools = assert_plan_tools_allowed(step.tools) or default_tools_for(step.worker_type)
        except ToolDenied as exc:
            raise PlanDenied(str(exc), status_code=403) from exc
    payload = {
        "query": query,
        "org_id": org_id,
        "actor_id": actor_id,
        "plan": plan.to_dict(),
        "library_on": bool(library_on),
    }
    run = AgentRun(
        matter_id=matter_id,
        conversation_id=conversation_id,
        agent_id=agent_id,
        status=STATUS_AWAITING,
        summary="Chief of Staff plan",
        kind="plan",
        payload_json=json.dumps(payload),
    )
    db.add(run)
    db.flush()
    workers = available_workers(db, org_id)
    tasks: list[AgentTask] = []
    for step in plan.steps:
        agent = workers.get(step.worker_type)
        task = AgentTask(
            matter_id=matter_id,
            conversation_id=conversation_id,
            assigned_by_agent_id=agent_id,
            worker_id=agent.id if agent else None,
            worker_type=step.worker_type,
            instruction=step.instruction or query,
            status=STATUS_AWAITING,
            payload_json=json.dumps(
                {
                    "query": query,
                    "org_id": org_id,
                    "actor_id": actor_id,
                    "parent_run_id": run.id,
                    "tools": list(step.tools),
                    "order": step.order,
                }
            ),
        )
        db.add(task)
        tasks.append(task)
    db.flush()
    return run, tasks


def tasks_for_run(db: Session, run: AgentRun) -> list[AgentTask]:
    rows = db.query(AgentTask).filter(AgentTask.matter_id == run.matter_id).all()
    out: list[AgentTask] = []
    for task in rows:
        payload = _loads(task.payload_json)
        if payload.get("parent_run_id") == run.id:
            out.append(task)
    out.sort(key=lambda t: int(_loads(t.payload_json).get("order") or 0))
    return out


def plan_from_run(run: AgentRun, tasks: list[AgentTask] | None = None) -> Plan:
    data = _loads(run.payload_json).get("plan") or {}
    steps: list[PlanStep] = []
    raw_steps = data.get("steps") or []
    if raw_steps:
        for i, item in enumerate(raw_steps):
            if not isinstance(item, dict):
                continue
            steps.append(
                PlanStep(
                    worker_type=str(item.get("worker_type") or ""),
                    instruction=str(item.get("instruction") or ""),
                    tools=list(item.get("tools") or []),
                    order=int(item.get("order") or i),
                )
            )
    elif tasks:
        for i, task in enumerate(tasks):
            payload = _loads(task.payload_json)
            steps.append(
                PlanStep(
                    worker_type=task.worker_type,
                    instruction=task.instruction or "",
                    tools=list(payload.get("tools") or []),
                    order=int(payload.get("order") or i),
                )
            )
    return Plan(
        workers=list(data.get("workers") or [s.worker_type for s in steps]),
        rationale=str(data.get("rationale") or ""),
        steps=steps,
    )


def plan_view(run: AgentRun, tasks: list[AgentTask]) -> dict:
    payload = _loads(run.payload_json)
    plan = payload.get("plan") or {}
    return {
        "run": {
            "id": run.id,
            "matter_id": run.matter_id,
            "conversation_id": run.conversation_id,
            "status": run.status,
            "kind": run.kind,
            "summary": run.summary,
        },
        "plan": {
            "rationale": plan.get("rationale") or "",
            "workers": plan.get("workers") or [t.worker_type for t in tasks],
            "steps": [
                {
                    "id": t.id,
                    "worker_type": t.worker_type,
                    "label": _step_label(t.worker_type),
                    "instruction": t.instruction,
                    "status": t.status,
                    "tools": (_loads(t.payload_json).get("tools") or []),
                    "order": (_loads(t.payload_json).get("order") if _loads(t.payload_json).get("order") is not None else i),
                    "result": _loads(t.result_json) if t.status in {STATUS_COMPLETED, "failed"} else {},
                }
                for i, t in enumerate(tasks)
            ],
        },
    }


def _notes_from_results(results: list[dict]) -> list[dict]:
    notes = []
    for item in results:
        result = item.get("result") or {}
        hits = result.get("hits") or result.get("citations") or []
        notes.append(
            {
                "worker_type": result.get("worker_type") or item.get("worker_type") or "",
                "agent_name": result.get("worker") or result.get("agent_name") or "",
                "text": json.dumps(result, default=str)[:2000],
                "summary": result.get("worker") or result.get("worker_type") or "done",
                "citations": hits if isinstance(hits, list) else [],
            }
        )
    return notes


def approve_plan(
    db: Session,
    config: dict,
    run: AgentRun,
    actor=None,
    *,
    step_ids: list[str] | None = None,
    run_now: bool = False,
    library_on: bool = False,
) -> dict:
    """Flip approved steps to queued, or run the Cos assistant closed-tool loop.

    Tools never run before approve. Live path uses LangGraph workforce (parallel specialists + challenger, not one-shot keyword specialists) when run_now is True.
    """
    if run.kind != "plan":
        raise PlanDenied("not a plan run", status_code=400)
    if run.status in {STATUS_REJECTED, STATUS_CANCELLED}:
        raise PlanDenied("plan is rejected", status_code=400)
    if not library_on:
        library_on = bool(_loads(run.payload_json).get("library_on"))
    tasks = tasks_for_run(db, run)
    wanted = {s for s in (step_ids or []) if s}
    approved: list[AgentTask] = []
    events: list[dict] = []
    results: list[dict] = []
    for task in tasks:
        if wanted and task.id not in wanted:
            continue
        if task.status not in _HOLD_STATUSES:
            continue
        tools = _loads(task.payload_json).get("tools") or []
        try:
            assert_plan_tools_allowed(tools)
        except ToolDenied as exc:
            raise PlanDenied(str(exc), status_code=403) from exc
        task.status = STATUS_QUEUED
        db.flush()
        approved.append(task)

    if run_now:
        for task in approved:
            task.status = STATUS_RUNNING
        db.flush()
        from donna_api.graph_runtime import run_workforce_for_plan
        from donna_api.models import Agent

        payload = _loads(run.payload_json)
        query = str(payload.get("query") or "")
        plan = plan_from_run(run, tasks)
        cos = db.get(Agent, run.agent_id) if run.agent_id else None
        if cos is None:
            org_id = str(payload.get("org_id") or "")
            cos = (
                db.query(Agent)
                .filter(Agent.org_id == org_id, Agent.kind == "chief_of_staff")
                .first()
            )
        if cos is None:
            raise PlanDenied("Chief of Staff is not configured", status_code=500)
        actor_id = str(payload.get("actor_id") or (getattr(actor, "id", "") if actor else ""))
        text, evs, notes = run_workforce_for_plan(
            db,
            config,
            matter_id=run.matter_id,
            org_id=str(payload.get("org_id") or ""),
            actor_id=actor_id,
            run_id=run.id,
            query=query,
            plan=plan,
            agent=cos,
            approved=True,
            library_on=library_on,
        )
        events.extend(evs)
        results.append({"run_id": run.id, "worker_type": "workforce", "result": {"text": text}})
        for task in approved:
            task.status = STATUS_COMPLETED
            task.result_json = json.dumps({"assistant": True, "text": (text or "")[:4000]}, default=str)
        pending = [t for t in tasks_for_run(db, run) if t.status in _HOLD_STATUSES]
        run.status = STATUS_COMPLETED if not pending else STATUS_RUNNING
        run.result_json = (text or "")[:4000]
        db.flush()
        view = plan_view(run, tasks_for_run(db, run))
        view["executed"] = True
        view["enqueued"] = []
        view["events"] = events
        view["results"] = results
        view["notes"] = notes or _notes_from_results(results)
        return view

    run.status = STATUS_APPROVED
    db.flush()
    enqueued: list[dict] = []
    from donna_api.jobs import enqueue_assistant_run

    ok = enqueue_assistant_run(run.id)
    enqueued.append({"run_id": run.id, "arq": bool(ok), "kind": "assistant"})
    if ok:
        view = plan_view(run, tasks_for_run(db, run))
        view["executed"] = False
        view["enqueued"] = enqueued
        view["events"] = events
        view["results"] = results
        view["notes"] = _notes_from_results(results)
        return view

    # Queue unavailable: run workforce in-process. Never fall back to one-shot specialists.
    for task in approved:
        task.status = STATUS_RUNNING
    db.flush()
    from donna_api.graph_runtime import run_workforce_for_plan
    from donna_api.models import Agent

    payload = _loads(run.payload_json)
    query = str(payload.get("query") or "")
    plan = plan_from_run(run, tasks)
    cos = db.get(Agent, run.agent_id) if run.agent_id else None
    if cos is None:
        org_id = str(payload.get("org_id") or "")
        cos = (
            db.query(Agent)
            .filter(Agent.org_id == org_id, Agent.kind == "chief_of_staff")
            .first()
        )
    if cos is None:
        raise PlanDenied(
            "Chief of Staff is not configured; cannot run assistant without queue",
            status_code=500,
        )
    actor_id = str(payload.get("actor_id") or (getattr(actor, "id", "") if actor else ""))
    text, evs, notes = run_workforce_for_plan(
        db,
        config,
        matter_id=run.matter_id,
        org_id=str(payload.get("org_id") or ""),
        actor_id=actor_id,
        run_id=run.id,
        query=query,
        plan=plan,
        agent=cos,
        approved=True,
        library_on=library_on,
    )
    events.extend(evs)
    results.append({"run_id": run.id, "worker_type": "workforce", "result": {"text": text}})
    for task in approved:
        task.status = STATUS_COMPLETED
        task.result_json = json.dumps({"assistant": True, "text": (text or "")[:4000]}, default=str)
    pending = [t for t in tasks_for_run(db, run) if t.status in _HOLD_STATUSES]
    run.status = STATUS_COMPLETED if not pending else STATUS_RUNNING
    run.result_json = (text or "")[:4000]
    db.flush()
    view = plan_view(run, tasks_for_run(db, run))
    view["executed"] = True
    view["enqueued"] = enqueued
    view["events"] = events
    view["results"] = results
    view["notes"] = notes or _notes_from_results(results)
    view["queue_fallback"] = "in_process_workforce"
    return view



def reject_plan(db: Session, run: AgentRun, reason: str = "") -> dict:
    """Cancel without running tools."""
    if run.kind != "plan":
        raise PlanDenied("not a plan run", status_code=400)
    tasks = tasks_for_run(db, run)
    for task in tasks:
        if task.status in _CANCELABLE:
            task.status = STATUS_REJECTED
            task.result_json = json.dumps({"rejected": True, "reason": reason})
    run.status = STATUS_REJECTED
    run.result_json = json.dumps({"rejected": True, "reason": reason})
    db.flush()
    return plan_view(run, tasks)


def run_specialist(
    db: Session,
    config: dict,
    *,
    matter_id: str,
    org_id: str,
    actor_id: str,
    worker_type: str,
    query: str,
    parent_run_id: str | None = None,
    conversation_id: str | None = None,
) -> dict:
    workers = available_workers(db, org_id)
    agent = workers.get(worker_type)
    if agent is None:
        return {
            "worker_type": worker_type,
            "status": "skipped",
            "summary": f"{worker_type} is idle or not configured",
            "citations": [],
            "text": "",
        }
    box = Sandbox(db, config, matter_id, actor_id)
    citations: list[dict] = []
    text = ""
    extra = ""
    if worker_type == "retriever":
        result = box.invoke("vault_search", query=query, k=8)
        hits = (result.data or {}).get("hits") or []
        citations = hits
        text = _format_hits(hits) or "No vault passages matched."
    elif worker_type == "reviewer":
        listed = box.invoke("list_files")
        files = (listed.data or {}).get("files") or []
        search = box.invoke("vault_search", query=query, k=8)
        hits = (search.data or {}).get("hits") or []
        citations = hits
        names = ", ".join(f.get("filename") or "" for f in files) or "none"
        text = f"Reviewer scanned files: {names}.\n" + (_format_hits(hits) or "No matching passages.")
    elif worker_type == "researcher":
        denied = box.invoke("web_search", query=query)
        extra = denied.error or "web_search off"
        search = box.invoke("vault_search", query=query, k=10)
        hits = (search.data or {}).get("hits") or []
        citations = hits
        text = f"Researcher stayed in-vault ({extra}).\n" + (_format_hits(hits) or "No additional passages.")
    elif worker_type == "tabular_extractor":
        search = box.invoke("vault_search", query=query, k=8)
        hits = (search.data or {}).get("hits") or []
        citations = hits
        text = "Tabular extract (vault-backed):\n" + (_format_hits(hits) or "No matching passages.")
    elif worker_type == "challenger":
        from donna_harness.challenger import challenge_draft

        challenged = challenge_draft(query, mode="flag")
        text = challenged.cleaned
        extra = json.dumps(
            {
                "verified": challenged.verified_count,
                "unverified": challenged.unverified_count,
                "flagged": challenged.flagged,
            }
        )
    elif worker_type == "drafter":
        search = box.invoke("vault_search", query=query, k=6)
        hits = (search.data or {}).get("hits") or []
        citations = hits
        body = "# Deliverable\n\n" + (_format_hits(hits) or "No vault context.")
        written = box.invoke("write_output", filename="deliverable.md", content=body)
        extra = json.dumps(written.data)
        text = f"Drafted deliverable {written.data.get('filename')}.\n" + body
    else:
        search = box.invoke("vault_search", query=query, k=6)
        hits = (search.data or {}).get("hits") or []
        citations = hits
        text = _format_hits(hits)

    model_note = ""
    specialist_usage: dict = {}
    inf_configured = bool(str((config.get("inference") or {}).get("base_url") or "").strip()) or bool(agent.provider_id)
    if inf_configured and agent.model_name:
        try:
            base, key, model, fb_base, fb_key, fb_model = provider_pair(db, config, agent)
            specialist_msgs = [
                {
                    "role": "system",
                    "content": (
                        f"You are Donna's {agent.name} ({worker_type}). "
                        f"{agent.instructions or SPECIALIST_INSTRUCTIONS.get(worker_type, '')} "
                        "Sandbox is network-off. Closed tools only. Cite vault locators as [n]. "
                        "Web search, Graph, MCP, and generic HTTP are off."
                    ),
                },
                {"role": "user", "content": f"Assignment: {query}\n\nClosed-tool notes:\n{text}"},
            ]
            model_note = complete_chat(
                config=config,
                base_url=base,
                api_key=key,
                model=model,
                messages=specialist_msgs,
                fallback_base_url=fb_base,
                fallback_api_key=fb_key,
                fallback_model=fb_model,
                usage_out=specialist_usage,
            )
            text = model_note or text
            if not specialist_usage.get("prompt_tokens") and not specialist_usage.get("completion_tokens"):
                specialist_usage["prompt_tokens"] = estimate_tokens(
                    *(str(m.get("content") or "") for m in specialist_msgs)
                )
                specialist_usage["completion_tokens"] = estimate_tokens(text)
                specialist_usage["estimated"] = True
            specialist_usage["model_name"] = model or agent.model_name or ""
            specialist_usage["recorded"] = True
        except (InferenceNotConfigured, EgressDenied) as exc:
            extra = str(exc)
        except Exception as exc:
            extra = f"specialist model failed: {exc}"

    task = AgentTask(
        matter_id=matter_id,
        conversation_id=conversation_id,
        worker_id=agent.id,
        worker_type=worker_type,
        instruction=query,
        status="completed",
        payload_json=json.dumps({"query": query, "org_id": org_id, "actor_id": actor_id, "parent_run_id": parent_run_id}),
        result_json=json.dumps({"text": text[:8000], "citations": citations, "extra": extra}),
    )
    db.add(task)
    child = AgentRun(
        matter_id=matter_id,
        conversation_id=conversation_id,
        agent_id=agent.id,
        status="completed",
        summary=f"{agent.name} turn",
        kind="specialist",
        payload_json=json.dumps({"query": query}),
        result_json=text[:4000],
        parent_id=parent_run_id,
    )
    db.add(child)
    db.flush()
    if specialist_usage.get("recorded"):
        record_usage(
            db,
            org_id=org_id,
            user_id=actor_id,
            group_id=resolve_group_id(db, actor_id),
            business_unit_id=None,
            matter_id=matter_id,
            conversation_id=conversation_id,
            agent_run_id=child.id,
            model_name=str(specialist_usage.get("model_name") or agent.model_name or ""),
            prompt_tokens=int(specialist_usage.get("prompt_tokens") or 0),
            completion_tokens=int(specialist_usage.get("completion_tokens") or 0),
            event_type="orchestrate",
            tokens_estimated=bool(specialist_usage.get("estimated", True)),
        )
    return {
        "worker_type": worker_type,
        "agent_id": agent.id,
        "agent_name": agent.name,
        "status": "completed",
        "summary": f"{agent.name} completed",
        "text": text,
        "citations": citations,
        "model_name": agent.model_name,
        "task_id": task.id,
    }


def synthesize(
    db: Session,
    config: dict,
    *,
    cos: Agent,
    query: str,
    plan: Plan,
    notes: list[dict],
    history: list[dict],
    usage_out: dict | None = None,
    memory_block: str = "",
) -> Iterator[str]:
    cites = []
    blocks = [f"Plan: {plan.rationale}", f"Specialists: {', '.join(plan.workers) or 'none'}"]
    for n in notes:
        blocks.append(f"## {n.get('agent_name') or n.get('worker_type')}\n{n.get('text') or n.get('summary')}")
        cites.extend(n.get("citations") or [])
    vault_block = ""
    if cites:
        vault_block = "Vault passages:\n" + _format_hits(cites)
    system = (
        "You are Donna's Chief of Staff for a legal matter. "
        "The user always talks to you. You plan and coordinate specialists; the user does not chat them directly. "
        "When vault passages are provided, ground the answer and cite them as [n]. "
        "Do not invent locators. Web search, Graph, MCP, and generic HTTP are off."
    )
    messages = [{"role": "system", "content": system}]
    if memory_block:
        messages.append({"role": "system", "content": memory_block})
    if vault_block:
        messages.append({"role": "system", "content": vault_block})
    messages.append({"role": "system", "content": "Specialist notes:\n" + "\n\n".join(blocks)})
    messages.extend(history)

    base, key, model, fb_base, fb_key, fb_model = provider_pair(db, config, cos)
    if not (base or "").strip():
        # Fail closed: do not call a public host. Still return the coordinated result.
        summary = ["Chief of Staff coordinated specialists without a bound inference endpoint."]
        summary.append(plan.rationale)
        for n in notes:
            label = n.get("agent_name") or n.get("worker_type")
            summary.append(f"{label}: {n.get('summary') or 'done'}")
            if n.get("text"):
                summary.append(n["text"][:2000])
        if not notes:
            summary.append(
                "no provider configured: inference.base_url is empty; Donna will not call a public model host"
            )
        yield "\n\n".join(summary)
        return
    try:
        yield from stream_chat(
            config=config,
            base_url=base,
            api_key=key,
            model=model,
            messages=messages,
            fallback_base_url=fb_base,
            fallback_api_key=fb_key,
            fallback_model=fb_model,
            usage_out=usage_out,
        )
    except InferenceNotConfigured as exc:
        yield str(exc)
    except EgressDenied as exc:
        yield str(exc)


def collect_citations(notes: list[dict]) -> list[dict]:
    out = []
    seen = set()
    for n in notes:
        for h in n.get("citations") or []:
            key = (h.get("file_id"), h.get("locator"), h.get("quote"))
            if key in seen:
                continue
            seen.add(key)
            out.append(h)
    return out
