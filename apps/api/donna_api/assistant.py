"""Production Counsel runtime. plan_turn() is preview-only."""

from __future__ import annotations

import json
from typing import Any, Callable

from sqlalchemy.orm import Session

from donna_api.citations import pin_from_hit
from donna_api.llm import complete_chat_tools, provider_pair
from donna_api.models import Agent, AgentRun, File, Matter
from donna_api.sandbox import Sandbox, enabled_slugs
from donna_harness.graphs import run_assistant_graph
from donna_harness.loop import LlmDecision, LoopState

STATUS_RUNNING = "running"
STATUS_INTERRUPTED = "interrupted"
STATUS_COMPLETED = "completed"
KIND_ASSISTANT = "assistant"


def _loads(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def matter_context_pack(db: Session, matter: Matter) -> str:
    files = (
        db.query(File)
        .filter(File.matter_id == matter.id, File.deleted_at.is_(None))
        .all()
    )
    names = ", ".join(f.filename for f in files) or "(no files)"
    client = getattr(matter, "client", "") or ""
    jurisdiction = getattr(matter, "jurisdiction", "") or ""
    lines = [
        f"Matter: {matter.title}",
        f"Matter id: {matter.id}",
    ]
    if client:
        lines.append(f"Client: {client}")
    if jurisdiction:
        lines.append(f"Jurisdiction: {jurisdiction}")
    lines.append(f"Files: {names}")
    lines.append("Standing instructions: (none until phase 6)")
    return "\n".join(lines)


def _counsel_agent(db: Session, org_id: str) -> Agent | None:
    return (
        db.query(Agent)
        .filter(Agent.org_id == org_id, Agent.kind == "chief_of_staff", Agent.enabled.is_(True))
        .first()
    )


def _invoke_llm_factory(db: Session, config: dict, agent: Agent | None) -> Callable:
    def invoke_llm(messages: list[dict], schemas: list[dict]) -> LlmDecision:
        if agent is None:
            return LlmDecision(content="Chief of Staff is not configured.")
        base, key, model, fb_base, fb_key, fb_model = provider_pair(db, config, agent)
        raw = complete_chat_tools(
            config=config,
            base_url=base,
            api_key=key,
            model=model,
            messages=messages,
            tools=schemas,
            fallback_base_url=fb_base,
            fallback_api_key=fb_key,
            fallback_model=fb_model,
            task_class="chat",
        )
        return LlmDecision(
            content=str(raw.get("content") or ""),
            tool_calls=list(raw.get("tool_calls") or []),
        )

    return invoke_llm


def _invoke_tool_factory(box: Sandbox) -> Callable:
    def invoke_tool(name: str, **kwargs: Any):
        return box.invoke(name, **kwargs)

    return invoke_tool


def _persist(run: AgentRun, state: LoopState, extra: dict | None = None) -> None:
    payload = _loads(run.payload_json)
    payload["loop"] = state.to_dict()
    if extra:
        payload.update(extra)
    run.payload_json = json.dumps(payload, default=str)
    run.status = state.status or STATUS_RUNNING
    run.result_json = json.dumps(
        {
            "text": state.text,
            "citations": state.citations,
            "artifacts": state.artifacts,
            "events": state.events,
            "pending_writes": state.pending_writes,
            "status": state.status,
        },
        default=str,
    )
    if state.status == STATUS_COMPLETED:
        run.summary = (state.text or "Counsel completed")[:240]
    elif state.status == STATUS_INTERRUPTED:
        run.summary = "Counsel awaiting write approval"


def _view(run: AgentRun, state: LoopState) -> dict:
    pins = []
    for item in state.citations:
        if isinstance(item, dict):
            pin = pin_from_hit(item)
            if pin.get("file_id") and "href" not in pin:
                pin["href"] = f"/v1/files/{pin['file_id']}/span"
            pins.append(pin)
    return {
        "run_id": run.id,
        "kind": KIND_ASSISTANT,
        "status": state.status,
        "text": state.text,
        "citations": pins,
        "artifacts": list(state.artifacts),
        "events": list(state.events),
        "pending_writes": list(state.pending_writes),
        "thread_id": state.thread_id or run.id,
        "planner": "run_tool_loop",
    }


def run_assistant_turn(
    db: Session,
    config: dict,
    *,
    matter: Matter,
    org_id: str,
    actor_id: str,
    query: str,
    conversation_id: str | None = None,
    agent_id: str | None = None,
    require_approve_writes: bool = True,
    run: AgentRun | None = None,
) -> dict:
    """Matter-scoped Counsel ReAct turn. Production planner."""
    agent = _counsel_agent(db, org_id)
    if agent_id is None and agent is not None:
        agent_id = agent.id
    box = Sandbox(db, config, matter.id, actor_id)
    slugs = enabled_slugs(db)
    state = LoopState()
    extra = {"query": query, "org_id": org_id, "actor_id": actor_id}
    if run is None:
        run = AgentRun(
            matter_id=matter.id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            status=STATUS_RUNNING,
            summary="Counsel turn",
            kind=KIND_ASSISTANT,
            payload_json=json.dumps(extra),
        )
        db.add(run)
        db.flush()
    else:
        payload = _loads(run.payload_json)
        if payload.get("loop"):
            state = LoopState.from_dict(payload["loop"])
    state.thread_id = state.thread_id or run.id
    result = run_assistant_graph(
        invoke_llm=_invoke_llm_factory(db, config, agent),
        invoke_tool=_invoke_tool_factory(box),
        query=query,
        context=matter_context_pack(db, matter),
        state=state,
        enabled_slugs=slugs,
        require_approve_writes=require_approve_writes,
        thread_id=state.thread_id,
    )
    _persist(run, result, extra)
    db.flush()
    return _view(run, result)


def resume_assistant_turn(
    db: Session,
    config: dict,
    run: AgentRun,
    *,
    actor_id: str,
    approve_pending: bool = True,
) -> dict:
    """Resume after process restart or lawyer approve of pending writes."""
    if run.kind != KIND_ASSISTANT:
        raise ValueError("not an assistant run")
    payload = _loads(run.payload_json)
    state = LoopState.from_dict(payload.get("loop") or {})
    matter = db.get(Matter, run.matter_id)
    if matter is None:
        raise ValueError("matter not found")
    org_id = str(payload.get("org_id") or getattr(matter, "org_id", "") or "")
    agent = _counsel_agent(db, org_id) if org_id else None
    box = Sandbox(db, config, run.matter_id, actor_id or str(payload.get("actor_id") or ""))
    result = run_assistant_graph(
        invoke_llm=_invoke_llm_factory(db, config, agent),
        invoke_tool=_invoke_tool_factory(box),
        query=str(payload.get("query") or ""),
        context=matter_context_pack(db, matter),
        state=state,
        enabled_slugs=enabled_slugs(db),
        require_approve_writes=True,
        approve_pending=approve_pending,
        thread_id=state.thread_id or run.id,
    )
    _persist(run, result)
    db.flush()
    return _view(run, result)
