"""Closed-tool gate used by chat/skills. Bash forever off; egress Admin-gated."""

from __future__ import annotations

from donna_harness.policy import (
    ADMIN_GATED_TOOLS,
    CLOSED_TOOLS,
    FORBIDDEN_TOOLS,
    FOREVER_FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
    catalog_tools,
    resolve_tool,
)

__all__ = [
    "ADMIN_GATED_TOOLS",
    "CLOSED_TOOLS",
    "FORBIDDEN_TOOLS",
    "FOREVER_FORBIDDEN_TOOLS",
    "ToolDenied",
    "assert_tool_allowed",
]


def assert_tool_allowed(name: str, enabled_slugs: set[str] | None = None) -> str:
    """Resolve skill-slug aliases, then gate on closed / Admin-gated tools.

    When ``enabled_slugs`` is None, only the catalog allowlist is checked (no skill
    enablement gate) — used by /tools/invoke and skill execute. Pass a set to
    enforce Skill.enabled rows the same way the Counsel loop does.
    Forever-forbidden tools (bash*) are always denied.
    """
    tool = (name or "").strip()
    canon = resolve_tool(tool)
    if tool in FOREVER_FORBIDDEN_TOOLS or canon in FOREVER_FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off forever: bash and bash_sandbox stay disabled "
            "(Admin cannot enable host-shell tools)"
        )
    if enabled_slugs is None:
        if canon not in catalog_tools():
            raise ToolDenied(f"unknown tool {tool}: sandbox only exposes closed and Admin-gated tools")
        return canon
    return assert_closed_tool(tool, enabled_slugs)
