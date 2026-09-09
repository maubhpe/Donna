"""Closed-tool allowlist. Sandbox network is off except these tools."""

from __future__ import annotations

CLOSED_TOOLS = {
    "vault_search",
    "read_file",
    "list_files",
    "grep_files",
    "write_output",
    "edit_output",
    "cite",
    "produce_office",
}

FORBIDDEN_TOOLS = {
    "web_search",
    "http_fetch",
    "fetch_url",
    "bash",
    "bash_sandbox",
    "graph",
    "mcp",
    "http",
}

SKILL_FOR_TOOL = {
    "read_file": "read_matter_files",
    "list_files": "read_matter_files",
    "vault_search": "search_vault",
    "grep_files": "search_vault",
    "cite": "cite_sources",
    "write_output": "write_deliverable",
    "edit_output": "write_deliverable",
    "produce_office": "write_deliverable",
}

TOOL_ALIASES = {
    "read_matter_files": "list_files",
    "search_vault": "vault_search",
    "cite_sources": "cite",
    "write_deliverable": "write_output",
    "draft_docx": "produce_office",
    "draft_office": "produce_office",
}


class ToolDenied(RuntimeError):
    pass


def resolve_tool(name: str) -> str:
    raw = (name or "").strip()
    return TOOL_ALIASES.get(raw, raw)


def assert_closed_tool(name: str, enabled_slugs: set[str]) -> str:
    tool = resolve_tool(name)
    if tool in FORBIDDEN_TOOLS or name in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{name} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    if tool not in CLOSED_TOOLS:
        raise ToolDenied(f"unknown tool {name}: sandbox only exposes closed tools")
    slug = SKILL_FOR_TOOL.get(tool)
    if slug and slug not in enabled_slugs:
        raise ToolDenied(f"skill {slug} is disabled")
    return tool
