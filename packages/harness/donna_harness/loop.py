"""Closed-tool agent loop. Production planner lives here, not keyword heuristics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from donna_harness.policy import (
    CLOSED_TOOLS,
    FORBIDDEN_TOOLS,
    SKILL_FOR_TOOL,
    TOOL_ALIASES,
    ToolDenied,
    assert_closed_tool,
    resolve_tool as canonical_tool,
)

WRITE_TOOLS = frozenset({"write_output", "edit_output", "write_deliverable", "produce_office", "draft_docx", "draft_office", "fill_form", "fill_template", "form_fill", "produce_docx"})
MAX_STEPS = 8

InvokeTool = Callable[..., Any]
InvokeLlm = Callable[[list[dict], list[dict]], "LlmDecision"]


@dataclass
class LlmDecision:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)


@dataclass
class LoopState:
    messages: list[dict] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)
    artifacts: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    pending_writes: list[dict] = field(default_factory=list)
    status: str = "running"
    text: str = ""
    thread_id: str = ""

    def to_dict(self) -> dict:
        return {
            "messages": list(self.messages),
            "citations": list(self.citations),
            "artifacts": list(self.artifacts),
            "events": list(self.events),
            "pending_writes": list(self.pending_writes),
            "status": self.status,
            "text": self.text,
            "thread_id": self.thread_id,
        }

    @classmethod
    def from_dict(cls, raw: dict | None) -> "LoopState":
        data = raw or {}
        return cls(
            messages=list(data.get("messages") or []),
            citations=list(data.get("citations") or []),
            artifacts=list(data.get("artifacts") or []),
            events=list(data.get("events") or []),
            pending_writes=list(data.get("pending_writes") or []),
            status=str(data.get("status") or "running"),
            text=str(data.get("text") or ""),
            thread_id=str(data.get("thread_id") or ""),
        )


_TOOL_HELP = {
    "vault_search": "Search this matter vault and return cited passages.",
    "search_vault": "Search this matter vault (alias of vault_search).",
    "read_file": "Read one vault file by file_id.",
    "list_files": "List files in this matter vault (and opted-in Libraries).",
    "read_matter_files": "List and describe files in this matter vault.",
    "grep_files": "Search file text for a pattern.",
    "cite": "Attach a vault quote locator to the answer.",
    "cite_sources": "Attach vault quote locators (alias of cite).",
    "write_output": "Write a markdown/text deliverable into the matter output folder.",
    "write_deliverable": "Draft a text deliverable into the local output folder (alias of write_output).",
    "edit_output": "Replace an existing deliverable by output_id.",
    "produce_office": (
        "Produce DOCX/XLSX/PPTX/CSV Matter Outputs. Use for Draft Office, fill a Library "
        "Form-Template (e.g. natural language: fill form_f8 from Forms Library with client info), "
        "or export last answer. Pass template_item_id or template_name/template_filename. "
        "Never writes Library. Cite template filename in the reply; download chip URL in result."
    ),
    "draft_docx": "Alias of produce_office for drafting a Word file.",
    "draft_office": "Alias of produce_office.",
    "fill_form": "Alias of produce_office for Library Form-Template fill.",
    "fill_template": "Alias of produce_office for Library Form-Template fill.",
    "form_fill": "Alias of produce_office for Library Form-Template fill.",
    "produce_docx": "Alias of produce_office.",
}


def _tool_enabled(name: str, enabled_slugs: set[str] | None) -> bool:
    """When enabled_slugs is set, only advertise tools whose skill is on."""
    if enabled_slugs is None:
        return True
    canon = canonical_tool(name)
    if canon not in CLOSED_TOOLS:
        return False
    from donna_harness.policy import _skill_allows

    return _skill_allows(canon, enabled_slugs)


# Stable Admin → System Tools card order (DoD).
_CATALOG_ORDER = (
    "vault_search",
    "read_file",
    "list_files",
    "grep_files",
    "write_output",
    "edit_output",
    "cite",
    "produce_office",
)


def closed_tools_catalog() -> list[dict]:
    """Admin System Tools catalog entries for every closed canonical tool."""
    from donna_harness.policy import aliases_for_tool

    ordered = [n for n in _CATALOG_ORDER if n in CLOSED_TOOLS]
    ordered.extend(sorted(CLOSED_TOOLS - set(ordered)))
    return [
        {
            "name": name,
            "skill": SKILL_FOR_TOOL.get(name) or name,
            "description": _TOOL_HELP.get(name, f"Closed sandbox tool {name}."),
            "aliases": aliases_for_tool(name),
        }
        for name in ordered
    ]


def closed_tool_schemas(enabled_slugs: set[str] | None = None) -> list[dict]:
    """OpenAI-style tool schemas. Forbidden tools are never listed.

    Skill-slug aliases (read_matter_files, write_deliverable, …) are advertised
    alongside canonical names so QUICK_ACTIONS prompts can call them directly.
    When ``enabled_slugs`` is provided, disabled skills are omitted (no dead-end
    "skill is disabled" after the model picks a missing tool).
    """
    props = {
        "vault_search": {"query": {"type": "string"}, "k": {"type": "integer"}},
        "search_vault": {"query": {"type": "string"}, "k": {"type": "integer"}},
        "read_file": {"file_id": {"type": "string"}},
        "list_files": {},
        "read_matter_files": {},
        "grep_files": {"pattern": {"type": "string"}, "k": {"type": "integer"}},
        "cite": {
            "filename": {"type": "string"},
            "locator": {"type": "string"},
            "quote": {"type": "string"},
            "file_id": {"type": "string"},
            "chunk_id": {"type": "string"},
        },
        "cite_sources": {
            "filename": {"type": "string"},
            "locator": {"type": "string"},
            "quote": {"type": "string"},
            "file_id": {"type": "string"},
            "chunk_id": {"type": "string"},
        },
        "write_output": {
            "filename": {"type": "string"},
            "content": {"type": "string"},
            "mime": {"type": "string"},
        },
        "write_deliverable": {
            "filename": {"type": "string"},
            "content": {"type": "string"},
            "mime": {"type": "string"},
        },
        "edit_output": {"output_id": {"type": "string"}, "content": {"type": "string"}},
        "produce_office": {
            "format": {"type": "string", "description": "docx | xlsx | pptx | csv"},
            "filename": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "fields": {"type": "object", "description": "Form-Template placeholder values"},
            "template_item_id": {"type": "string", "description": "Library item id for Form-Template fill"},
            "template_name": {
                "type": "string",
                "description": "Library template filename/title (e.g. form_f8) when id unknown",
            },
            "template_filename": {"type": "string", "description": "Alias of template_name"},
            "source": {"type": "string", "description": "content (default) | last_answer"},
            "rows": {"type": "array"},
            "headers": {"type": "array"},
        },
        "draft_docx": {
            "filename": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "fields": {"type": "object"},
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "source": {"type": "string"},
        },
        "draft_office": {
            "format": {"type": "string"},
            "filename": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "fields": {"type": "object"},
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "source": {"type": "string"},
        },
        "fill_form": {
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "fields": {"type": "object"},
            "filename": {"type": "string"},
            "title": {"type": "string"},
        },
        "fill_template": {
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "fields": {"type": "object"},
            "filename": {"type": "string"},
        },
        "form_fill": {
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "fields": {"type": "object"},
        },
        "produce_docx": {
            "filename": {"type": "string"},
            "title": {"type": "string"},
            "content": {"type": "string"},
            "template_item_id": {"type": "string"},
            "template_name": {"type": "string"},
            "fields": {"type": "object"},
            "source": {"type": "string"},
        },
    }
    required = {
        "vault_search": ["query"],
        "search_vault": ["query"],
        "read_file": ["file_id"],
        "grep_files": ["pattern"],
        "cite": ["quote"],
        "cite_sources": ["quote"],
        "write_output": ["content"],
        "write_deliverable": ["content"],
        "edit_output": ["output_id", "content"],
        "produce_office": [],
        "draft_docx": [],
        "draft_office": [],
        "fill_form": [],
        "fill_template": [],
        "form_fill": [],
        "produce_docx": [],
    }
    names = sorted(set(CLOSED_TOOLS) | set(TOOL_ALIASES))
    out = []
    for name in names:
        if not _tool_enabled(name, enabled_slugs):
            continue
        fields = props.get(name) or {}
        out.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": _TOOL_HELP.get(name, f"Closed sandbox tool {name}. Network is off."),
                    "parameters": {
                        "type": "object",
                        "properties": fields,
                        "required": required.get(name) or [],
                    },
                },
            }
        )
    return out


def assert_tool_name(name: str, enabled_slugs: set[str] | None = None) -> str:
    tool = (name or "").strip()
    if tool in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    return assert_closed_tool(tool, enabled_slugs or set())


def _normalize_calls(raw: list[dict] | None) -> list[dict]:
    calls = []
    for i, item in enumerate(raw or []):
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else item
        name = str(fn.get("name") or item.get("name") or "").strip()
        args = fn.get("arguments") if "arguments" in fn else item.get("arguments") or item.get("args") or {}
        if isinstance(args, str):
            import json

            try:
                args = json.loads(args or "{}")
            except json.JSONDecodeError:
                args = {"_raw": args}
        if not isinstance(args, dict):
            args = {}
        calls.append({"id": str(item.get("id") or f"call_{i}"), "name": name, "arguments": args})
    return calls


def run_tool_loop(
    *,
    invoke_llm: InvokeLlm,
    invoke_tool: InvokeTool,
    state: LoopState | None = None,
    enabled_slugs: set[str] | None = None,
    require_approve_writes: bool = False,
    approve_pending: bool = False,
    max_steps: int = MAX_STEPS,
) -> LoopState:
    """ReAct loop over closed tools. Writes run immediately unless approve is required."""
    box = state or LoopState()
    slugs = enabled_slugs if enabled_slugs is not None else set()
    schemas = closed_tool_schemas(slugs)

    if approve_pending and box.pending_writes:
        for call in list(box.pending_writes):
            result = _exec_tool(invoke_tool, call, slugs, box)
            box.events.append({"type": "tool", "name": call["name"], "status": "approved"})
            canon = canonical_tool(call["name"])
            if canon in {"write_output", "edit_output", "produce_office"} and isinstance(result, dict):
                box.artifacts.append(result)
        box.pending_writes = []
        box.status = "running"

    if box.status == "interrupted" and box.pending_writes and not approve_pending:
        return box

    for _ in range(max(1, max_steps)):
        decision = invoke_llm(box.messages, schemas)
        if not isinstance(decision, LlmDecision):
            decision = LlmDecision(content=str(decision or ""))
        calls = _normalize_calls(decision.tool_calls)
        if decision.content:
            box.text = decision.content
            box.messages.append({"role": "assistant", "content": decision.content})
        if not calls:
            box.status = "completed"
            return box

        held: list[dict] = []
        for call in calls:
            name = call.get("name") or ""
            try:
                canon = assert_tool_name(name, slugs)
            except ToolDenied as exc:
                box.events.append({"type": "tool_denied", "name": name, "error": str(exc)})
                box.messages.append({"role": "tool", "name": name, "content": str(exc)})
                continue
            call = {**call, "name": canon}
            if require_approve_writes and canon in {"write_output", "edit_output", "produce_office"}:
                held.append(call)
                box.events.append({"type": "interrupt", "name": canon, "status": "awaiting_approval"})
                continue
            result = _exec_tool(invoke_tool, call, slugs, box)
            box.events.append({"type": "tool", "name": canon, "status": "ok"})
            if canon in {"write_output", "edit_output", "produce_office"} and isinstance(result, dict):
                box.artifacts.append(result)
        if held:
            box.pending_writes = held
            box.status = "interrupted"
            return box
    box.status = "completed"
    return box


def _exec_tool(invoke_tool: InvokeTool, call: dict, slugs: set[str], box: LoopState) -> dict:
    name = canonical_tool(call["name"])
    args = call.get("arguments") or {}
    raw = invoke_tool(name, **args)
    data = _tool_payload(raw)
    hits = data.get("hits") or data.get("citations") or []
    if isinstance(hits, list):
        box.citations.extend(h for h in hits if isinstance(h, dict))
    if name == "cite" and data:
        box.citations.append(data)
    box.messages.append(
        {
            "role": "tool",
            "name": name,
            "tool_call_id": call.get("id") or "",
            "content": _clip(data),
        }
    )
    return data


def _tool_payload(raw: Any) -> dict:
    if raw is None:
        return {}
    data = getattr(raw, "data", None)
    if isinstance(data, dict):
        err = getattr(raw, "error", "") or ""
        if err and not getattr(raw, "ok", True):
            return {"error": err}
        return data
    if isinstance(raw, dict):
        return raw
    return {"result": str(raw)}


def _clip(data: dict) -> str:
    import json

    text = json.dumps(data, default=str)
    return text[:4000]


def resume_loop(state: LoopState, **kwargs) -> LoopState:
    """Resume after process restart or lawyer approve."""
    return run_tool_loop(state=state, approve_pending=True, **kwargs)
