"""Bridge FastAPI control plane ↔ LangGraph assistant harness.

Tools always go through Sandbox. Inference uses configured base_url only.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from sqlalchemy.orm import Session

from donna_api.llm import complete_chat, provider_pair
from donna_api.runtime import postgres_url
from donna_api.sandbox import Sandbox, enabled_slugs
from donna_harness.checkpoint import get_checkpointer
from donna_harness.graphs.assistant import parse_model_payload, run_assistant_loop
from donna_harness.plan import ASSISTANT_CLOSED_TOOLS, Plan
from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS
from donna_shared.egress import EgressDenied
from donna_shared.inference import InferenceNotConfigured

ASSISTANT_SYSTEM = (
    "You are Donna's Chief of Staff for a legal matter. "
    "Use only closed matter tools. Never call web_search, fetch_url, bash, Graph, MCP, or generic HTTP. "
    "When you need a tool, reply with ONLY JSON: "
    '{"tool_calls":[{"name":"vault_search","args":{"query":"..."}}]}. '
    "When finished, reply with ONLY JSON: "
    '{"content":"your answer with [n] citations"}. '
    "Do not invent locators. Prefer vault_search, then read_file, then write_output for deliverables."
)


def _tool_protocol_hint(allowed: list[str]) -> str:
    return (
        "Allowed closed tools: "
        + ", ".join(allowed)
        + ". Respond with tool_calls JSON or final content JSON only."
    )


def make_sandbox_tool_fn(box: Sandbox):
    def tool_fn(name: str, args: dict[str, Any]) -> dict[str, Any]:
        result = box.invoke(name, **(args or {}))
        return {"ok": result.ok, "data": result.data or {}, "error": result.error or ""}

    return tool_fn


def make_model_fn(
    db: Session,
    config: dict,
    agent,
    *,
    usage_out: dict | None = None,
):
    """Build a ModelFn that uses configured inference or fails closed (no public host)."""

    def model_fn(messages: list[dict[str, Any]], allowed_tools: list[str]) -> dict[str, Any]:
        # Strip tool_calls from history for plain chat APIs; keep tool results as content.
        normalized: list[dict[str, Any]] = []
        for m in messages:
            role = str(m.get("role") or "")
            if role == "tool":
                normalized.append(
                    {
                        "role": "user",
                        "content": f"Tool {m.get('name')}: {m.get('content')}",
                    }
                )
                continue
            content = str(m.get("content") or "")
            if role == "assistant" and m.get("tool_calls"):
                content = content or json.dumps({"tool_calls": m.get("tool_calls")})
            if role in {"system", "user", "assistant"}:
                normalized.append({"role": role, "content": content})
        # Ensure tool protocol hint is present.
        if not any(_tool_protocol_hint(allowed_tools) in str(m.get("content") or "") for m in normalized):
            normalized.insert(1 if normalized and normalized[0].get("role") == "system" else 0,
                              {"role": "system", "content": _tool_protocol_hint(allowed_tools)})
        try:
            base, key, model, fb_base, fb_key, fb_model = provider_pair(db, config, agent)
        except Exception as exc:
            return {"role": "assistant", "content": str(exc), "tool_calls": []}
        if not (base or "").strip() and not (fb_base or "").strip():
            # Fail closed: no public model default.
            return {
                "role": "assistant",
                "content": (
                    "no provider configured: inference.base_url is empty; "
                    "Donna will not call a public model host"
                ),
                "tool_calls": [],
            }
        try:
            text = complete_chat(
                config=config,
                base_url=base,
                api_key=key,
                model=model,
                messages=normalized,
                fallback_base_url=fb_base,
                fallback_api_key=fb_key,
                fallback_model=fb_model,
                usage_out=usage_out,
            )
        except (InferenceNotConfigured, EgressDenied) as exc:
            return {"role": "assistant", "content": str(exc), "tool_calls": []}
        except Exception as exc:
            return {"role": "assistant", "content": f"model call failed: {exc}", "tool_calls": []}
        return parse_model_payload(text)

    return model_fn


def allowed_tools_from_plan(plan: Plan | None) -> list[str]:
    tools: list[str] = []
    if plan is not None:
        for step in plan.steps:
            for t in step.tools or []:
                if t in CLOSED_TOOLS and t not in FORBIDDEN_TOOLS and t not in tools:
                    tools.append(t)
    return tools or list(ASSISTANT_CLOSED_TOOLS)


def run_assistant_for_plan(
    db: Session,
    config: dict,
    *,
    matter_id: str,
    org_id: str,
    actor_id: str,
    run_id: str,
    query: str,
    plan: Plan | None,
    agent,
    approved: bool = True,
    history: list[dict] | None = None,
    max_turns: int = 8,
    usage_out: dict | None = None,
    library_on: bool = False,
    document_context: str = "",
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Execute the approved assistant graph. Returns (final_text, events, notes)."""
    if not approved:
        return "Plan is awaiting approval. No tools ran.", [], []

    from donna_harness.events import plan_event

    step_payload: list[dict] = []
    if plan is not None:
        for i, s in enumerate(plan.steps or []):
            step_payload.append(
                {
                    "id": getattr(s, "id", None) or f"step-{i}",
                    "worker_type": s.worker_type,
                    "label": s.worker_type.replace("_", " ").title(),
                    "status": "running",
                    "tools": list(s.tools or []),
                    "order": s.order,
                }
            )
        if not step_payload and plan.workers:
            for i, w in enumerate(plan.workers):
                step_payload.append(
                    {
                        "id": f"step-{i}",
                        "worker_type": w,
                        "label": str(w).replace("_", " ").title(),
                        "status": "running",
                        "tools": [],
                        "order": i,
                    }
                )
    start_events = [plan_event(run_id, step_payload)]

    box = Sandbox(
        db, config, matter_id, actor_id, library_on=library_on, org_id=org_id
    )
    slugs = enabled_slugs(db)
    tool_fn = make_sandbox_tool_fn(box)
    model_fn = make_model_fn(db, config, agent, usage_out=usage_out)
    dsn = postgres_url(config)
    checkpointer = get_checkpointer(dsn)
    allowed = allowed_tools_from_plan(plan)
    system = ASSISTANT_SYSTEM
    try:
        from donna_api.memory import memory_system_suffix

        mem = memory_system_suffix(
            db, org_id=org_id, actor_id=actor_id, matter_id=matter_id
        )
        if mem:
            system = system + "\n\n" + mem
    except Exception:
        pass
    doc = (document_context or "").strip()
    if doc:
        system = (
            system
            + "\n\nOpen document context (Word pane; treat as extra matter context, not vault):\n"
            + doc[:12000]
        )
    final, events = run_assistant_loop(
        model_fn=model_fn,
        tool_fn=tool_fn,
        user_text=query,
        run_id=run_id,
        approved=True,
        max_turns=max_turns,
        allowed_tools=allowed,
        checkpointer=checkpointer,
        thread_id=run_id,
        system_prompt=system,
        enabled_slugs=slugs,
        history=history,
    )
    events = start_events + list(events or [])
    text = str(final.get("final_text") or "")
    citations = list(box.citations)
    notes = [
        {
            "worker_type": "assistant",
            "agent_name": getattr(agent, "name", None) or "Chief of Staff",
            "text": text[:4000],
            "summary": "assistant closed-tool loop",
            "citations": citations,
        }
    ]
    # Persist checkpoint thread id on the run payload when possible.
    try:
        from donna_api.models import AgentRun

        run = db.get(AgentRun, run_id)
        if run is not None:
            try:
                payload = json.loads(run.payload_json or "{}")
            except json.JSONDecodeError:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload["checkpoint_thread_id"] = run_id
            payload["assistant_final"] = text[:4000]
            run.payload_json = json.dumps(payload)
            db.flush()
    except Exception:
        pass
    return text, events, notes


def stream_assistant_for_plan(
    db: Session,
    config: dict,
    **kwargs: Any,
) -> Iterator[dict[str, Any]]:
    text, events, notes = run_assistant_for_plan(db, config, **kwargs)
    for ev in events:
        yield ev
    if text and not any(e.get("type") == "token" for e in events):
        yield {"type": "token", "text": text, "run_id": kwargs.get("run_id") or ""}
    yield {"type": "assistant_done", "text": text, "notes": notes}


def run_workforce_for_plan(
    db: Session,
    config: dict,
    *,
    matter_id: str,
    org_id: str,
    actor_id: str,
    run_id: str,
    query: str,
    plan: Plan | None,
    agent,
    approved: bool = True,
    history: list[dict] | None = None,
    max_turns: int = 4,
    usage_out: dict | None = None,
    library_on: bool = False,
    document_context: str = "",
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Execute parallel workforce graph after plan approve. Returns (final_text, events, notes)."""
    if not approved:
        return "Plan is awaiting approval. No workers ran.", [], []

    from donna_harness.graphs.workforce import run_workforce

    box = Sandbox(
        db, config, matter_id, actor_id, library_on=library_on, org_id=org_id
    )
    tool_fn = make_sandbox_tool_fn(box)
    doc = (document_context or "").strip()
    if doc:
        query = (
            (query or "")
            + "\n\nOpen document context (Word pane):\n"
            + doc[:12000]
        )
    # Prefer deterministic closed-tool workers unless inference is configured.
    model_fn = None
    try:
        base, _key, _model, fb_base, _fk, _fm = provider_pair(db, config, agent)
        if (base or "").strip() or (fb_base or "").strip():
            model_fn = make_model_fn(db, config, agent, usage_out=usage_out)
    except Exception:
        model_fn = None

    dsn = postgres_url(config)
    checkpointer = get_checkpointer(dsn)
    final, events = run_workforce(
        query=query,
        run_id=run_id,
        plan=plan,
        approved=True,
        model_fn=model_fn,
        tool_fn=tool_fn,
        checkpointer=checkpointer,
        thread_id=run_id,
        max_worker_turns=max_turns,
    )
    text = str(final.get("final_text") or final.get("challenged_text") or "")
    notes = list(final.get("notes") or [])
    if not notes:
        notes = [
            {
                "worker_type": "workforce",
                "agent_name": getattr(agent, "name", None) or "Chief of Staff",
                "text": text[:4000],
                "summary": "workforce parallel specialists",
                "citations": list(box.citations),
            }
        ]
    # Attach sandbox citations onto notes that lack them
    for n in notes:
        if not n.get("citations") and box.citations:
            n["citations"] = list(box.citations)
    try:
        from donna_api.models import AgentRun

        run = db.get(AgentRun, run_id)
        if run is not None:
            try:
                payload = json.loads(run.payload_json or "{}")
            except json.JSONDecodeError:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload["checkpoint_thread_id"] = run_id
            payload["workforce_final"] = text[:4000]
            payload["challenge"] = final.get("challenge") or {}
            payload["conflicts"] = final.get("conflicts") or []
            run.payload_json = json.dumps(payload)
            db.flush()
    except Exception:
        pass
    _ = history  # reserved for CoS synthesis context
    _ = org_id
    return text, list(events or []), notes


def stream_workforce_for_plan(
    db: Session,
    config: dict,
    **kwargs: Any,
) -> Iterator[dict[str, Any]]:
    text, events, notes = run_workforce_for_plan(db, config, **kwargs)
    for ev in events:
        yield ev
    if text and not any(e.get("type") == "token" for e in events):
        yield {"type": "token", "text": text, "run_id": kwargs.get("run_id") or ""}
    yield {"type": "assistant_done", "text": text, "notes": notes}
