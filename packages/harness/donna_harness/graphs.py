"""Named graphs around the closed-tool loop.

Durable interrupt/resume lives in AgentRun.payload_json (Postgres).
LangGraph MemorySaver is in-process only; missing langgraph is allowed in unit tests.
"""

from __future__ import annotations

from typing import Any, Callable, TypedDict

from donna_harness.loop import LlmDecision, LoopState, run_tool_loop


class AssistantState(TypedDict, total=False):
    loop: dict
    query: str


def _compile_assistant(
    invoke_llm: Callable | None = None,
    invoke_tool: Callable | None = None,
    enabled_slugs: set[str] | None = None,
    require_approve_writes: bool = True,
    approve_pending: bool = False,
):
    try:
        from langgraph.graph import END, START, StateGraph
        from langgraph.checkpoint.memory import MemorySaver
    except Exception:  # pragma: no cover - optional in unit tests
        return None

    slugs = enabled_slugs or set()

    def node(state: AssistantState) -> AssistantState:
        box = LoopState.from_dict(state.get("loop") or {})
        if invoke_llm is None or invoke_tool is None:
            return {"loop": box.to_dict(), "query": state.get("query") or ""}
        result = run_tool_loop(
            invoke_llm=invoke_llm,
            invoke_tool=invoke_tool,
            state=box,
            enabled_slugs=slugs,
            require_approve_writes=require_approve_writes,
            approve_pending=approve_pending,
        )
        return {"loop": result.to_dict(), "query": state.get("query") or ""}

    graph = StateGraph(AssistantState)
    graph.add_node("loop", node)
    graph.add_edge(START, "loop")
    graph.add_edge("loop", END)
    return graph.compile(checkpointer=MemorySaver())


ASSISTANT_GRAPH = _compile_assistant()


# Fallback when caller omits agent instructions (matches donna_api.agent_defaults).
_DEFAULT_LA_INSTRUCTIONS = (
    "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. "
    "The user always talks to you."
)

_CLOSED_TOOL_POLICY = (
    "Use only closed sandbox tools registered in this session. "
    "Cite vault locators. Never call web_search, fetch_url, bash, graph, mcp, or http. "
    "Skill-slug tools are available when enabled: read_matter_files (list vault files), "
    "search_vault, cite_sources, write_deliverable (draft into the matter output folder). "
    "Canonical names list_files, read_file, vault_search, cite, write_output also work. "
    "When the lawyer asks for matter files, call read_matter_files or list_files. "
    "When they ask for a memo or deliverable, call write_deliverable or write_output."
)


def run_assistant_graph(
    *,
    invoke_llm: Callable,
    invoke_tool: Callable,
    query: str,
    context: str = "",
    state: LoopState | None = None,
    enabled_slugs: set[str] | None = None,
    require_approve_writes: bool = True,
    approve_pending: bool = False,
    thread_id: str = "",
    system_instructions: str = "",
) -> LoopState:
    """Named graph `assistant`. Lawyer talks only to Legal Assistant (Counsel)."""
    box = state or LoopState(thread_id=thread_id)
    if thread_id:
        box.thread_id = thread_id
    if query and not any(m.get("role") == "user" and m.get("content") == query for m in box.messages):
        role = (system_instructions or "").strip() or _DEFAULT_LA_INSTRUCTIONS
        system = f"{role}\n\n{_CLOSED_TOOL_POLICY}"
        if context:
            system += f"\n\nMatter context:\n{context[:4000]}"
        box.messages.append({"role": "system", "content": system})
        box.messages.append({"role": "user", "content": query})

    compiled = _compile_assistant(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        enabled_slugs=enabled_slugs,
        require_approve_writes=require_approve_writes,
        approve_pending=approve_pending,
    )
    if compiled is not None and thread_id:
        try:
            out = compiled.invoke(
                {"loop": box.to_dict(), "query": query},
                config={"configurable": {"thread_id": thread_id}},
            )
            return LoopState.from_dict((out or {}).get("loop") or box.to_dict())
        except Exception:
            pass

    return run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=box,
        enabled_slugs=enabled_slugs,
        require_approve_writes=require_approve_writes,
        approve_pending=approve_pending,
    )


def graph_available() -> bool:
    return ASSISTANT_GRAPH is not None
