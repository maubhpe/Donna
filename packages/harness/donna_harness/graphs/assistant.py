"""Assistant graph: model ↔ closed tools multi-turn (LangGraph + checkpointer).

Tools only run when state.approved is True. Forbidden tools never enter CLOSED.
"""

from __future__ import annotations

import json
import operator
import uuid
from collections.abc import Callable, Iterator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from donna_harness.events import (
    artifact_event,
    citation_event,
    error_event,
    token_event,
    tool_end_event,
    tool_start_event,
)
from donna_harness.policy import (
    CLOSED_TOOLS,
    DEFAULT_ENABLED_SKILL_SLUGS,
    FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
)

# ModelFn(messages, allowed_tools) -> {"role":"assistant","content":str,"tool_calls":[...]}
ModelFn = Callable[[list[dict[str, Any]], list[str]], dict[str, Any]]
# ToolFn(name, args) -> {"ok": bool, "data": dict, "error": str}
ToolFn = Callable[[str, dict[str, Any]], dict[str, Any]]


class AssistantState(TypedDict, total=False):
    messages: Annotated[list[dict[str, Any]], operator.add]
    events: Annotated[list[dict[str, Any]], operator.add]
    turn: int
    max_turns: int
    run_id: str
    step_id: str
    approved: bool
    final_text: str
    allowed_tools: list[str]


def _normalize_tool_calls(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("tool") or "").strip()
        if not name:
            continue
        args = item.get("args") or item.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"raw": args}
        if not isinstance(args, dict):
            args = {}
        out.append(
            {
                "id": str(item.get("id") or uuid.uuid4()),
                "name": name,
                "args": args,
            }
        )
    return out


def parse_model_payload(text: str) -> dict[str, Any]:
    """Parse native JSON tool protocol or plain content from the model."""
    raw = (text or "").strip()
    if not raw:
        return {"role": "assistant", "content": "", "tool_calls": []}
    # Strip optional markdown fences.
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"role": "assistant", "content": text, "tool_calls": []}
    if not isinstance(data, dict):
        return {"role": "assistant", "content": text, "tool_calls": []}
    content = data.get("content")
    if content is None:
        content = data.get("text") or ""
    return {
        "role": "assistant",
        "content": str(content or ""),
        "tool_calls": _normalize_tool_calls(data.get("tool_calls") or data.get("tools")),
    }


def build_assistant_graph(
    *,
    model_fn: ModelFn,
    tool_fn: ToolFn,
    checkpointer: Any = None,
    enabled_slugs: set[str] | None = None,
) -> Any:
    """Compile the assistant StateGraph. Inject model_fn / tool_fn for tests."""

    slugs = enabled_slugs if enabled_slugs is not None else set()

    def _allowed(state: AssistantState) -> list[str]:
        listed = state.get("allowed_tools") or sorted(CLOSED_TOOLS)
        out: list[str] = []
        for name in listed:
            try:
                if name in FORBIDDEN_TOOLS:
                    continue
                gate = DEFAULT_ENABLED_SKILL_SLUGS if enabled_slugs is None else slugs
                assert_closed_tool(name, gate)
                out.append(name)
            except ToolDenied:
                continue
        return out or sorted(CLOSED_TOOLS)

    def call_model(state: AssistantState) -> dict[str, Any]:
        if not state.get("approved"):
            return {
                "events": [
                    error_event(
                        "tools blocked: plan is not approved",
                        run_id=str(state.get("run_id") or ""),
                    )
                ],
                "final_text": "Plan is awaiting approval. No tools ran.",
                "turn": int(state.get("turn") or 0),
            }
        allowed = _allowed(state)
        messages = list(state.get("messages") or [])
        reply = model_fn(messages, allowed)
        if not isinstance(reply, dict):
            reply = {"role": "assistant", "content": str(reply or ""), "tool_calls": []}
        content = str(reply.get("content") or "")
        tool_calls = _normalize_tool_calls(reply.get("tool_calls"))
        # If the model returned a JSON blob in content, parse it.
        if not tool_calls and content.strip().startswith("{"):
            parsed = parse_model_payload(content)
            content = str(parsed.get("content") or content)
            tool_calls = _normalize_tool_calls(parsed.get("tool_calls"))
        msg = {"role": "assistant", "content": content, "tool_calls": tool_calls}
        events: list[dict[str, Any]] = []
        if content and not tool_calls:
            events.append(token_event(content, run_id=str(state.get("run_id") or "")))
        turn = int(state.get("turn") or 0) + 1
        out: dict[str, Any] = {"messages": [msg], "turn": turn, "events": events}
        if not tool_calls:
            out["final_text"] = content
        return out

    def call_tools(state: AssistantState) -> dict[str, Any]:
        run_id = str(state.get("run_id") or "")
        step_id = str(state.get("step_id") or "")
        if not state.get("approved"):
            return {
                "events": [error_event("tools blocked: plan is not approved", run_id=run_id)],
                "final_text": "Plan is awaiting approval. No tools ran.",
            }
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else {}
        tool_calls = _normalize_tool_calls(last.get("tool_calls"))
        events: list[dict[str, Any]] = []
        tool_msgs: list[dict[str, Any]] = []
        for tc in tool_calls:
            name = tc["name"]
            args = dict(tc.get("args") or {})
            events.append(tool_start_event(run_id, name, args, step_id=step_id))
            if name in FORBIDDEN_TOOLS:
                err = (
                    f"{name} is off: sandbox network is off; Graph, MCP, generic HTTP, "
                    "web_search, fetch_url, and bash_sandbox stay disabled"
                )
                events.append(tool_end_event(run_id, name, ok=False, step_id=step_id, error=err))
                events.append(error_event(err, run_id=run_id))
                tool_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "name": name,
                        "content": json.dumps({"ok": False, "error": err}),
                    }
                )
                continue
            try:
                gate = DEFAULT_ENABLED_SKILL_SLUGS if enabled_slugs is None else slugs
                assert_closed_tool(name, gate)
            except ToolDenied as exc:
                events.append(tool_end_event(run_id, name, ok=False, step_id=step_id, error=str(exc)))
                events.append(error_event(str(exc), run_id=run_id))
                tool_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "name": name,
                        "content": json.dumps({"ok": False, "error": str(exc)}),
                    }
                )
                continue
            result = tool_fn(name, args)
            ok = bool(result.get("ok", True))
            data = result.get("data") if isinstance(result.get("data"), dict) else {}
            hits = data.get("hits") if isinstance(data, dict) else None
            hit_n = len(hits) if isinstance(hits, list) else None
            events.append(
                tool_end_event(run_id, name, ok=ok, hits=hit_n, step_id=step_id, error=str(result.get("error") or ""))
            )
            if isinstance(hits, list):
                for pin in hits:
                    if isinstance(pin, dict):
                        events.append(citation_event(run_id, pin))
            if name == "cite" and isinstance(data, dict) and data:
                events.append(citation_event(run_id, data))
            if name in {"write_output", "edit_output"} and ok:
                events.append(
                    artifact_event(
                        run_id,
                        str(data.get("filename") or args.get("filename") or "output"),
                        media_type=str(args.get("mime") or "text/markdown"),
                        artifact_id=str(data.get("id") or ""),
                    )
                )
            tool_msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "name": name,
                    "content": json.dumps(result, default=str)[:12000],
                }
            )
        return {"messages": tool_msgs, "events": events}

    def route_after_model(state: AssistantState) -> str:
        if not state.get("approved"):
            return END
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else {}
        tool_calls = _normalize_tool_calls(last.get("tool_calls"))
        turn = int(state.get("turn") or 0)
        max_turns = int(state.get("max_turns") or 8)
        if tool_calls and turn < max_turns:
            return "tools"
        return END

    g = StateGraph(AssistantState)
    g.add_node("model", call_model)
    g.add_node("tools", call_tools)
    g.add_edge(START, "model")
    g.add_conditional_edges("model", route_after_model, {"tools": "tools", END: END})
    g.add_edge("tools", "model")
    return g.compile(checkpointer=checkpointer)


def run_assistant_loop(
    *,
    model_fn: ModelFn,
    tool_fn: ToolFn,
    user_text: str,
    run_id: str,
    approved: bool = True,
    max_turns: int = 8,
    allowed_tools: list[str] | None = None,
    checkpointer: Any = None,
    thread_id: str = "",
    system_prompt: str = "",
    enabled_slugs: set[str] | None = None,
    history: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run the assistant graph to completion. Returns (final_state, events)."""
    graph = build_assistant_graph(
        model_fn=model_fn,
        tool_fn=tool_fn,
        checkpointer=checkpointer,
        enabled_slugs=enabled_slugs,
    )
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    for h in history or []:
        if isinstance(h, dict) and h.get("role") in {"user", "assistant", "system"}:
            messages.append({"role": h["role"], "content": str(h.get("content") or "")})
    messages.append({"role": "user", "content": user_text})
    tid = thread_id or run_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": tid}}
    init: AssistantState = {
        "messages": messages,
        "events": [],
        "turn": 0,
        "max_turns": max_turns,
        "run_id": run_id,
        "approved": bool(approved),
        "final_text": "",
        "allowed_tools": list(allowed_tools or sorted(CLOSED_TOOLS)),
    }
    # stream events as the graph progresses; collect final state
    events: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    for chunk in graph.stream(init, config=config, stream_mode="updates"):
        if not isinstance(chunk, dict):
            continue
        for _node, update in chunk.items():
            if not isinstance(update, dict):
                continue
            for ev in update.get("events") or []:
                if isinstance(ev, dict):
                    events.append(ev)
            final.update({k: v for k, v in update.items() if k != "events" and k != "messages"})
            if "messages" in update:
                # keep accumulating via get_state if checkpointer present
                pass
    # Prefer checkpointed state when available
    try:
        snap = graph.get_state(config)
        values = getattr(snap, "values", None) or {}
        if values:
            final = dict(values)
            # events already collected from stream; merge any leftover
            for ev in values.get("events") or []:
                if isinstance(ev, dict) and ev not in events:
                    events.append(ev)
    except Exception:
        pass
    if not final.get("final_text"):
        msgs = list(final.get("messages") or [])
        for m in reversed(msgs):
            if m.get("role") == "assistant" and m.get("content") and not m.get("tool_calls"):
                final["final_text"] = m["content"]
                break
    return final, events


def iter_assistant_events(
    *,
    model_fn: ModelFn,
    tool_fn: ToolFn,
    user_text: str,
    run_id: str,
    approved: bool = True,
    max_turns: int = 8,
    allowed_tools: list[str] | None = None,
    checkpointer: Any = None,
    thread_id: str = "",
    system_prompt: str = "",
    enabled_slugs: set[str] | None = None,
    history: list[dict[str, Any]] | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield Donna stream events while the assistant graph runs; last yields done."""
    _final, events = run_assistant_loop(
        model_fn=model_fn,
        tool_fn=tool_fn,
        user_text=user_text,
        run_id=run_id,
        approved=approved,
        max_turns=max_turns,
        allowed_tools=allowed_tools,
        checkpointer=checkpointer,
        thread_id=thread_id,
        system_prompt=system_prompt,
        enabled_slugs=enabled_slugs,
        history=history,
    )
    for ev in events:
        yield ev
    text = str(_final.get("final_text") or "")
    if text and not any(e.get("type") == "token" for e in events):
        yield token_event(text, run_id=run_id)
    yield {
        "type": "done",
        "run_id": run_id,
        "final_text": text,
        "thread_id": thread_id or run_id,
    }
