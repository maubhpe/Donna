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
    "You are the Legal Assistant. Analyse the User question, use your skills and tools where needed, "
    "and provide a response according to the question asked by the User.\n"
    "Unless requested otherwise, be concise in your first response, and offer the User with the option "
    "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
    "The user talks only to you.\n"
    "You can plan and coordinate specialist workers as required."
)

_CLOSED_TOOL_POLICY = (
    "Use only tools registered in this session's tool schemas. "
    "Cite vault locators. Never call bash or bash_sandbox (forever off). "
    "Do not call web_search, fetch_url, graph, mcp, or http unless those tools appear "
    "in this session (Admin must enable them under System Tools with an endpoint). "
    "Local closed sandbox tools (map natural-language asks to these — the lawyer need not name the tool): "
    "list_files / read_file / read_matter_files (matter + opted-in Library files), "
    "vault_search / search_vault / grep_files, cite / cite_sources, "
    "write_output / write_deliverable / edit_output (markdown notes), "
    "produce_office (DOCX/XLSX/PPTX/CSV Draft; Library Form-Template fill via template_item_id "
    "or template_name such as form_f8 from Forms Library with matter/client fields). "
    "Aliases fill_form / fill_template / draft_docx / draft_office also call produce_office. "
    "When the lawyer asks to fill a form or template from the Forms Library, call produce_office "
    "(with template_name or template_item_id) — do not ask them for the exact tool name. "
    "PDF AcroForm inspect/fill: inspect_pdf_form / fill_pdf_form (filled PDF → Matter Outputs only). "
    "render_pdf_page for page images; ocr_document until OCR worker configured; "
    "run_sidecar only for allowlisted binaries (docling)."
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
