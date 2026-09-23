"""Closed-tool agent loop. Production planner lives here, not keyword heuristics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from donna_harness.policy import (
    ADMIN_GATED_TOOLS,
    CLOSED_TOOLS,
    CONNECTOR_KIND_FOR_TOOL,
    FOREVER_FORBIDDEN_TOOLS,
    SKILL_FOR_TOOL,
    TOOL_ALIASES,
    ToolDenied,
    assert_closed_tool,
    catalog_tools,
    resolve_tool as canonical_tool,
)

WRITE_TOOLS = frozenset({"write_output", "edit_output", "write_deliverable", "produce_office", "draft_docx", "draft_office", "fill_form", "fill_template", "form_fill", "produce_docx", "fill_pdf_form"})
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
    "inspect_pdf_form": "Inspect PDF AcroForm field names/types/values (local; Matter or Library read).",
    "fill_pdf_form": "Fill PDF AcroForm fields and write Matter Outputs only ({matter_id}/outputs/). Never Library.",
    "ocr_document": "OCR a document (fail-closed until an OCR worker is configured).",
    "render_pdf_page": "Rasterize one PDF page to PNG image bytes (local).",
    "run_sidecar": "Run an allowlisted local sidecar binary (default: docling). Empty allowlist denies. No shell string; network off.",
    "web_search": "Admin-gated: query a configured search endpoint (Off until Admin enables + endpoint).",
    "fetch_url": "Admin-gated: HTTP GET a URL via configured fetch connector (Off until Admin enables + endpoint).",
    "http_fetch": "Alias of fetch_url.",
    "http": "Admin-gated: generic HTTP via configured connector (Off until Admin enables + endpoint).",
    "generic_http": "Alias of http.",
    "graph": "Admin-gated: Microsoft Graph via configured endpoint (Off until Admin enables + endpoint).",
    "mcp": "Admin-gated: MCP tool server via configured endpoint (Off until Admin enables + endpoint).",
}


def _tool_enabled(name: str, enabled_slugs: set[str] | None) -> bool:
    """When enabled_slugs is set, only advertise tools whose skill is on.

    Forever-forbidden tools are never advertised. Admin-gated egress tools are
    advertised only when their system skill is enabled (endpoint checked at invoke).
    """
    if enabled_slugs is None:
        # Caller did not pass skill gates — still never advertise bash*.
        canon = canonical_tool(name)
        return canon in catalog_tools()
    canon = canonical_tool(name)
    if canon in FOREVER_FORBIDDEN_TOOLS:
        return False
    if canon not in catalog_tools():
        return False
    from donna_harness.policy import _skill_allows

    return _skill_allows(canon, enabled_slugs)


# Stable Admin → System Tools card order (DoD): local closed first, then egress.
_CATALOG_ORDER = (
    "vault_search",
    "read_file",
    "list_files",
    "grep_files",
    "write_output",
    "edit_output",
    "cite",
    "produce_office",
    "inspect_pdf_form",
    "fill_pdf_form",
    "ocr_document",
    "render_pdf_page",
    "run_sidecar",
    "web_search",
    "fetch_url",
    "graph",
    "mcp",
    "http",
)


def closed_tools_catalog() -> list[dict]:
    """Admin System Tools catalog: local closed tools + admin-gated egress tools."""
    from donna_harness.policy import aliases_for_tool

    all_tools = catalog_tools()
    ordered = [n for n in _CATALOG_ORDER if n in all_tools]
    ordered.extend(sorted(all_tools - set(ordered)))
    out = []
    for name in ordered:
        gated = name in ADMIN_GATED_TOOLS
        out.append(
            {
                "name": name,
                "skill": SKILL_FOR_TOOL.get(name) or name,
                "description": _TOOL_HELP.get(
                    name,
                    (
                        f"Admin-gated egress tool {name}."
                        if gated
                        else f"Closed sandbox tool {name}."
                    ),
                ),
                "aliases": aliases_for_tool(name),
                "requires_egress": gated,
                "needs_endpoint": gated,
                "connector_kind": CONNECTOR_KIND_FOR_TOOL.get(name) or "",
                "admin_gated": gated,
            }
        )
    return out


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
        "inspect_pdf_form": {
            "file_id": {"type": "string", "description": "Matter file id (or Library item id when Library opted in)"},
            "filename": {"type": "string"},
        },
        "fill_pdf_form": {
            "file_id": {"type": "string"},
            "fields": {"type": "object", "description": "AcroForm field name → value"},
            "filename": {"type": "string", "description": "Output filename under Matter Outputs"},
            "dest_path": {"type": "string", "description": "Optional path hint; Library paths are rejected"},
        },
        "ocr_document": {
            "file_id": {"type": "string"},
            "filename": {"type": "string"},
        },
        "render_pdf_page": {
            "file_id": {"type": "string"},
            "page_index": {"type": "integer", "description": "0-based page index"},
            "scale": {"type": "number"},
            "filename": {"type": "string"},
        },
        "run_sidecar": {
            "binary": {"type": "string", "description": "Allowlisted sidecar name (e.g. docling)"},
            "args": {"type": "array", "description": "Argument list (no shell string)"},
            "stdin_text": {"type": "string"},
        },
        "web_search": {"query": {"type": "string"}, "k": {"type": "integer"}},
        "fetch_url": {"url": {"type": "string"}},
        "http_fetch": {"url": {"type": "string"}},
        "http": {
            "url": {"type": "string"},
            "method": {"type": "string"},
            "body": {"type": "string"},
        },
        "generic_http": {
            "url": {"type": "string"},
            "method": {"type": "string"},
            "body": {"type": "string"},
        },
        "graph": {"path": {"type": "string"}, "method": {"type": "string"}, "body": {"type": "string"}},
        "mcp": {"method": {"type": "string"}, "params": {"type": "object"}},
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
        "inspect_pdf_form": [],
        "fill_pdf_form": ["fields"],
        "ocr_document": [],
        "render_pdf_page": [],
        "run_sidecar": ["binary"],
        "web_search": ["query"],
        "fetch_url": ["url"],
        "http_fetch": ["url"],
        "http": ["url"],
        "generic_http": ["url"],
        "graph": ["path"],
        "mcp": ["method"],
    }
    names = sorted(catalog_tools() | set(TOOL_ALIASES))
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
                    "description": _TOOL_HELP.get(name, f"Sandbox tool {name}."),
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
    canon = canonical_tool(tool)
    if canon in FOREVER_FORBIDDEN_TOOLS or tool in FOREVER_FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off forever: bash and bash_sandbox stay disabled "
            "(Admin cannot enable host-shell tools)"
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
            box.events.append(
                {
                    "type": "tool",
                    "name": call["name"],
                    "status": "approved",
                    "skill": SKILL_FOR_TOOL.get(canonical_tool(call["name"])) or call["name"],
                }
            )
            canon = canonical_tool(call["name"])
            if canon in {"write_output", "edit_output", "produce_office", "fill_pdf_form"} and isinstance(result, dict):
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
        if not calls:
            # Final prose turn (no tools): record assistant content and complete.
            if decision.content:
                box.text = decision.content
                box.messages.append({"role": "assistant", "content": decision.content})
            box.status = "completed"
            return box

        # Always append OpenAI-shaped assistant tool_calls before any role:tool
        # (including denies/holds). Empty-content + tool_calls turns need this or
        # turn-2 history is invalid and the final answer stays empty.
        import json

        if decision.content:
            box.text = decision.content
        box.messages.append(
            {
                "role": "assistant",
                "content": decision.content if decision.content else None,
                "tool_calls": [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["arguments"] or {}),
                        },
                    }
                    for call in calls
                ],
            }
        )

        held: list[dict] = []
        for call in calls:
            name = call.get("name") or ""
            try:
                canon = assert_tool_name(name, slugs)
            except ToolDenied as exc:
                box.events.append(
                    {
                        "type": "tool_denied",
                        "name": name,
                        "error": str(exc),
                        "skill": SKILL_FOR_TOOL.get(canonical_tool(name)) or name,
                    }
                )
                box.messages.append(
                    {
                        "role": "tool",
                        "name": name,
                        "tool_call_id": call.get("id") or "",
                        "content": str(exc),
                    }
                )
                continue
            call = {**call, "name": canon}
            if require_approve_writes and canon in {"write_output", "edit_output", "produce_office", "fill_pdf_form"}:
                held.append(call)
                box.events.append(
                    {
                        "type": "interrupt",
                        "name": canon,
                        "status": "awaiting_approval",
                        "skill": SKILL_FOR_TOOL.get(canon) or canon,
                    }
                )
                continue
            result = _exec_tool(invoke_tool, call, slugs, box)
            box.events.append(
                {
                    "type": "tool",
                    "name": canon,
                    "status": "ok",
                    "skill": SKILL_FOR_TOOL.get(canon) or canon,
                }
            )
            if canon in {"write_output", "edit_output", "produce_office", "fill_pdf_form"} and isinstance(result, dict):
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
