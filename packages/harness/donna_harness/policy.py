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
    # TU1: produce_office is its own System Tools catalog entry; write_deliverable
    # remains a back-compat enable gate for installs that only seeded that pack.
    "produce_office": "produce_office",
}

TOOL_ALIASES = {
    "read_matter_files": "list_files",
    "search_vault": "vault_search",
    "cite_sources": "cite",
    "write_deliverable": "write_output",
    "draft_docx": "produce_office",
    "draft_office": "produce_office",
    "fill_form": "produce_office",
    "fill_template": "produce_office",
    "form_fill": "produce_office",
    "produce_docx": "produce_office",
}


class ToolDenied(RuntimeError):
    pass


def resolve_tool(name: str) -> str:
    raw = (name or "").strip()
    return TOOL_ALIASES.get(raw, raw)


def _skill_allows(tool: str, enabled_slugs: set[str]) -> bool:
    slug = SKILL_FOR_TOOL.get(tool)
    if not slug:
        return True
    if slug in enabled_slugs:
        return True
    # Pre-TU1 installs gated produce_office solely via write_deliverable.
    if tool == "produce_office" and "write_deliverable" in enabled_slugs:
        return True
    return False


def assert_closed_tool(name: str, enabled_slugs: set[str]) -> str:
    tool = resolve_tool(name)
    if tool in FORBIDDEN_TOOLS or name in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{name} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    if tool not in CLOSED_TOOLS:
        raise ToolDenied(f"unknown tool {name}: sandbox only exposes closed tools")
    if not _skill_allows(tool, enabled_slugs):
        slug = SKILL_FOR_TOOL.get(tool) or tool
        raise ToolDenied(f"skill {slug} is disabled")
    return tool
