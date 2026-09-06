"""Closed-tool gate used by chat/skills. Network tools stay off."""

from __future__ import annotations

from donna_harness.policy import (
    CLOSED_TOOLS,
    FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
    resolve_tool,
)

__all__ = ["CLOSED_TOOLS", "FORBIDDEN_TOOLS", "ToolDenied", "assert_tool_allowed"]


def assert_tool_allowed(name: str, enabled_slugs: set[str] | None = None) -> str:
    """Resolve skill-slug aliases, then gate on closed tools.

    When ``enabled_slugs`` is None, only the closed allowlist is checked (no skill
    enablement gate) — used by /tools/invoke and skill execute. Pass a set to
    enforce Skill.enabled rows the same way the Counsel loop does.
    """
    tool = (name or "").strip()
    if tool in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    if enabled_slugs is None:
        canon = resolve_tool(tool)
        if canon in FORBIDDEN_TOOLS:
            raise ToolDenied(
                f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
                "web_search, fetch_url, and bash_sandbox stay disabled"
            )
        if canon not in CLOSED_TOOLS:
            raise ToolDenied(f"unknown tool {tool}: sandbox only exposes closed tools")
        return canon
    return assert_closed_tool(tool, enabled_slugs)
