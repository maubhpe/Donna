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

# TC1: 1:1 tool → system skill slug (matches tool name).
SKILL_FOR_TOOL = {
    "vault_search": "vault_search",
    "read_file": "read_file",
    "list_files": "list_files",
    "grep_files": "grep_files",
    "write_output": "write_output",
    "edit_output": "edit_output",
    "cite": "cite",
    "produce_office": "produce_office",
}

# Legacy system packs still enable the mapped tools when present (pre-TC1 installs / tests).
LEGACY_SKILLS_FOR_TOOL = {
    "read_file": ("read_matter_files",),
    "list_files": ("read_matter_files",),
    "vault_search": ("search_vault",),
    "grep_files": ("search_vault",),
    "cite": ("cite_sources",),
    "write_output": ("write_deliverable",),
    "edit_output": ("write_deliverable",),
    # Pre-TU1 / shared write pack also gated produce_office.
    "produce_office": ("write_deliverable",),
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


def aliases_for_tool(tool: str) -> list[str]:
    """Secondary names that resolve to this canonical closed tool."""
    return sorted(alias for alias, canon in TOOL_ALIASES.items() if canon == tool)


def _skill_allows(tool: str, enabled_slugs: set[str]) -> bool:
    slug = SKILL_FOR_TOOL.get(tool)
    if not slug:
        return True
    if slug in enabled_slugs:
        return True
    for legacy in LEGACY_SKILLS_FOR_TOOL.get(tool, ()):
        if legacy in enabled_slugs:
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
