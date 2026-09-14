"""Production Counsel runtime. plan_turn() is preview-only."""

from __future__ import annotations

import json
from typing import Any, Callable

from sqlalchemy.orm import Session

from donna_api.agent_defaults import resolve_legal_assistant_instructions
from donna_api.citations import pin_from_hit
from donna_api.llm import complete_chat_tools, provider_pair
from donna_api.memory_items import memory_system_suffix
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


def matter_context_pack(
    db: Session,
    matter: Matter,
    *,
    actor_id: str = "",
    org_id: str = "",
    library_retrieval: bool = False,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> str:
    from donna_api.library_context import format_library_context_lines, library_opt_in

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
    # F3: Matter files are ALWAYS available to the agent on this matter.
    lines.append(f"Matter files (always available): {names}")
    use_library = library_opt_in(
        library_retrieval=library_retrieval,
        library_key=library_key,
        library_id=library_id,
        library_keys=library_keys,
        library_ids=library_ids,
    )
    lines.extend(
        format_library_context_lines(
            db,
            org_id or getattr(matter, "org_id", "") or "",
            library_on=use_library,
            library_key=library_key,
            library_id=library_id,
            library_keys=library_keys,
            library_ids=library_ids,
        )
    )
    suffix = memory_system_suffix(
        db,
        org_id=org_id or getattr(matter, "org_id", "") or "",
        actor_id=actor_id or "",
        matter_id=matter.id,
    )
    lines.append(suffix or "Standing instructions: (none)")
    # F1: inject enabled firm (+ actor user) skill contracts into Counsel context.
    try:
        from donna_api.skills_exec import skills_context_for_la

        skills_block = skills_context_for_la(db, actor_id=actor_id or "")
    except Exception:
        skills_block = ""
    if skills_block:
        lines.append(skills_block)
    return "\n".join(lines)


def _counsel_agent(db: Session, org_id: str) -> Agent | None:
    return (
        db.query(Agent)
        .filter(Agent.org_id == org_id, Agent.kind.in_(["legal_assistant", "chief_of_staff"]), Agent.enabled.is_(True))
        .first()
    )


def _invoke_llm_factory(
    db: Session,
    config: dict,
    agent: Agent | None,
    *,
    model_override: str = "",
    provider_id_override: str = "",
) -> Callable:
    def invoke_llm(messages: list[dict], schemas: list[dict]) -> LlmDecision:
        if agent is None:
            return LlmDecision(content="Legal Assistant is not configured.")
        base, key, model, fb_base, fb_key, fb_model = provider_pair(
            db,
            config,
            agent,
            model_override=model_override,
            provider_id_override=provider_id_override,
        )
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
    require_approve_writes: bool = False,
    run: AgentRun | None = None,
    library_retrieval: bool = False,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
    model_name: str = "",
    provider_id: str = "",
) -> dict:
    """Matter-scoped Counsel ReAct turn. Production planner. Send runs."""
    from donna_api.library_context import library_opt_in, normalize_library_keys

    agent = _counsel_agent(db, org_id)
    if agent_id is None and agent is not None:
        agent_id = agent.id
    lib_keys, lib_ids = normalize_library_keys(
        library_key, library_id, library_keys=library_keys, library_ids=library_ids
    )
    lib_key = lib_keys[0] if lib_keys else ""
    lib_id = lib_ids[0] if lib_ids else ""
    use_library = library_opt_in(
        library_retrieval=library_retrieval,
        library_key=lib_key,
        library_id=lib_id,
        library_keys=lib_keys,
        library_ids=lib_ids,
    )
    box = Sandbox(
        db,
        config,
        matter.id,
        actor_id,
        org_id=org_id,
        conversation_id=conversation_id or "",
        library_retrieval=use_library,
        library_key=lib_key,
        library_id=lib_id,
        library_keys=lib_keys,
        library_ids=lib_ids,
    )
    slugs = enabled_slugs(db)
    state = LoopState()
    extra = {
        "query": query,
        "org_id": org_id,
        "actor_id": actor_id,
        "library_retrieval": use_library,
        "library_key": lib_key,
        "library_id": lib_id,
        "library_keys": lib_keys,
        "library_ids": lib_ids,
        "model_name": (model_name or "").strip(),
        "provider_id": (provider_id or "").strip(),
    }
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
        invoke_llm=_invoke_llm_factory(
            db,
            config,
            agent,
            model_override=model_name or "",
            provider_id_override=provider_id or "",
        ),
        invoke_tool=_invoke_tool_factory(box),
        query=query,
        context=matter_context_pack(
            db,
            matter,
            actor_id=actor_id,
            org_id=org_id,
            library_retrieval=use_library,
            library_key=lib_key,
            library_id=lib_id,
            library_keys=lib_keys,
            library_ids=lib_ids,
        ),
        state=state,
        enabled_slugs=slugs,
        require_approve_writes=require_approve_writes,
        thread_id=state.thread_id,
        system_instructions=resolve_legal_assistant_instructions(agent),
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
    """Resume after process restart. Writes on the open matter do not wait for a second click."""
    if run.kind != KIND_ASSISTANT:
        raise ValueError("not an assistant run")
    payload = _loads(run.payload_json)
    state = LoopState.from_dict(payload.get("loop") or {})
    matter = db.get(Matter, run.matter_id)
    if matter is None:
        raise ValueError("matter not found")
    org_id = str(payload.get("org_id") or getattr(matter, "org_id", "") or "")
    agent = _counsel_agent(db, org_id) if org_id else None
    from donna_api.library_context import library_opt_in, normalize_library_keys

    raw_keys = payload.get("library_keys") or []
    raw_ids = payload.get("library_ids") or []
    if not isinstance(raw_keys, list):
        raw_keys = []
    if not isinstance(raw_ids, list):
        raw_ids = []
    lib_keys, lib_ids = normalize_library_keys(
        str(payload.get("library_key") or ""),
        str(payload.get("library_id") or ""),
        library_keys=[str(k) for k in raw_keys],
        library_ids=[str(i) for i in raw_ids],
    )
    lib_key = lib_keys[0] if lib_keys else ""
    lib_id = lib_ids[0] if lib_ids else ""
    use_library = library_opt_in(
        library_retrieval=bool(payload.get("library_retrieval")),
        library_key=lib_key,
        library_id=lib_id,
        library_keys=lib_keys,
        library_ids=lib_ids,
    )
    box = Sandbox(
        db,
        config,
        run.matter_id,
        actor_id or str(payload.get("actor_id") or ""),
        org_id=org_id,
        conversation_id=str(run.conversation_id or payload.get("conversation_id") or ""),
        library_retrieval=use_library,
        library_key=lib_key,
        library_id=lib_id,
        library_keys=lib_keys,
        library_ids=lib_ids,
    )
    result = run_assistant_graph(
        invoke_llm=_invoke_llm_factory(db, config, agent),
        invoke_tool=_invoke_tool_factory(box),
        query=str(payload.get("query") or ""),
        context=matter_context_pack(
            db,
            matter,
            actor_id=actor_id or str(payload.get("actor_id") or ""),
            org_id=org_id,
            library_retrieval=use_library,
            library_key=lib_key,
            library_id=lib_id,
            library_keys=lib_keys,
            library_ids=lib_ids,
        ),
        state=state,
        enabled_slugs=enabled_slugs(db),
        require_approve_writes=False,
        approve_pending=approve_pending,
        thread_id=state.thread_id or run.id,
        system_instructions=resolve_legal_assistant_instructions(agent),
    )
    _persist(run, result)
    db.flush()
    return _view(run, result)
