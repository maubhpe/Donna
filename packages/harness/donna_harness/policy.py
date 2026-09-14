"""Closed-tool allowlist + admin-gated egress. Bash stays forever off."""

from __future__ import annotations

# Local sandbox tools (always catalogued; skill-gated).
CLOSED_TOOLS = {
    "vault_search",
    "read_file",
    "list_files",
    "grep_files",
    "write_output",
    "edit_output",
    "cite",
    "produce_office",
    # CONST-T2 closed baseline A (always catalogued; skill-gated)
    "inspect_pdf_form",
    "fill_pdf_form",
    "ocr_document",
    "render_pdf_page",
    "run_sidecar",
}

# Forever-forbidden: cannot be Admin-enabled (TC2 keeps bash closed).
FOREVER_FORBIDDEN_TOOLS = {
    "bash",
    "bash_sandbox",
}

# Admin-gated egress tools: default Off / fail-closed until skill On + endpoint.
ADMIN_GATED_TOOLS = {
    "web_search",
    "fetch_url",
    "graph",
    "mcp",
    "http",
}

# Back-compat alias: callers that meant "always refuse" now only get bash*.
# Prefer FOREVER_FORBIDDEN_TOOLS / ADMIN_GATED_TOOLS in new code.
FORBIDDEN_TOOLS = set(FOREVER_FORBIDDEN_TOOLS)

# TC1/TC2: 1:1 tool → system skill slug (matches tool name for catalog tools).
SKILL_FOR_TOOL = {
    "vault_search": "vault_search",
    "read_file": "read_file",
    "list_files": "list_files",
    "grep_files": "grep_files",
    "write_output": "write_output",
    "edit_output": "edit_output",
    "cite": "cite",
    "produce_office": "produce_office",
    "inspect_pdf_form": "inspect_pdf_form",
    "fill_pdf_form": "fill_pdf_form",
    "ocr_document": "ocr_document",
    "render_pdf_page": "render_pdf_page",
    "run_sidecar": "run_sidecar",
    "web_search": "web_search",
    "fetch_url": "fetch_url",
    "graph": "graph",
    "mcp": "mcp",
    "http": "http",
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
    # TC2 egress aliases
    "http_fetch": "fetch_url",
    "generic_http": "http",
}

# Connector kind for each admin-gated canonical tool (config_json.endpoint).
CONNECTOR_KIND_FOR_TOOL = {
    "web_search": "web_search",
    "fetch_url": "fetch_url",
    "graph": "graph",
    "mcp": "mcp",
    "http": "http",
}


class ToolDenied(RuntimeError):
    pass


def resolve_tool(name: str) -> str:
    raw = (name or "").strip()
    return TOOL_ALIASES.get(raw, raw)


def aliases_for_tool(tool: str) -> list[str]:
    """Secondary names that resolve to this canonical closed/gated tool."""
    return sorted(alias for alias, canon in TOOL_ALIASES.items() if canon == tool)


def catalog_tools() -> set[str]:
    """Tools shown in Admin → System Tools (local closed + admin-gated egress)."""
    return set(CLOSED_TOOLS) | set(ADMIN_GATED_TOOLS)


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


def _forever_denied_message(name: str) -> str:
    return (
        f"{name} is off forever: bash and bash_sandbox stay disabled "
        "(Admin cannot enable host-shell tools)"
    )


def _gated_off_message(name: str) -> str:
    return (
        f"{name} is off: Admin has not enabled this egress tool "
        "(System Tools → On, with endpoint configured when required)"
    )


def assert_closed_tool(name: str, enabled_slugs: set[str]) -> str:
    """Allow local closed tools or Admin-enabled egress tools; bash stays denied."""
    tool = resolve_tool(name)
    if tool in FOREVER_FORBIDDEN_TOOLS or name in FOREVER_FORBIDDEN_TOOLS:
        raise ToolDenied(_forever_denied_message(name))
    if tool in ADMIN_GATED_TOOLS:
        if not _skill_allows(tool, enabled_slugs):
            raise ToolDenied(_gated_off_message(name))
        return tool
    if tool not in CLOSED_TOOLS:
        raise ToolDenied(f"unknown tool {name}: sandbox only exposes closed and Admin-gated tools")
    if not _skill_allows(tool, enabled_slugs):
        slug = SKILL_FOR_TOOL.get(tool) or tool
        raise ToolDenied(f"skill {slug} is disabled")
    return tool
