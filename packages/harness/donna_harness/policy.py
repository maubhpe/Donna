"""Closed-tool allowlist. Sandbox network is off except these tools."""

from __future__ import annotations

CLOSED_TOOLS = {
    "vault_search",
    "read_file",
    "list_files",
    "grep_files",
    "glob_files",
    "write_output",
    "edit_output",
    "cite",
    "extract_field",
    "verify_span",
    "extract_clauses",
    "redline_docx",
    "draft_counsel_memo",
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
    "glob_files": "read_matter_files",
    "vault_search": "search_vault",
    "grep_files": "search_vault",
    "cite": "cite_sources",
    "write_output": "write_deliverable",
    "edit_output": "write_deliverable",
    "extract_field": "extract_clauses",
    "verify_span": "cite_sources",
    "extract_clauses": "extract_clauses",
    "redline_docx": "redline_docx",
    "draft_counsel_memo": "draft_counsel_memo",
}

# Skills treated as enabled when the caller omits an explicit slug set (unit tests).
DEFAULT_ENABLED_SKILL_SLUGS = set(SKILL_FOR_TOOL.values())


class ToolDenied(RuntimeError):
    pass


def assert_closed_tool(name: str, enabled_slugs: set[str]) -> str:
    tool = (name or "").strip()
    if tool in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    if tool not in CLOSED_TOOLS:
        raise ToolDenied(f"unknown tool {tool}: sandbox only exposes closed tools")
    slug = SKILL_FOR_TOOL.get(tool)
    if slug and slug not in enabled_slugs:
        raise ToolDenied(f"skill {slug} is disabled")
    return tool
