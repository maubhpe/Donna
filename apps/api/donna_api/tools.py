"""Closed-tool gate used by chat/skills. Network tools stay off."""

from __future__ import annotations

from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS, ToolDenied, assert_closed_tool

__all__ = ["CLOSED_TOOLS", "FORBIDDEN_TOOLS", "ToolDenied", "assert_tool_allowed"]


def assert_tool_allowed(name: str, enabled_slugs: set[str] | None = None) -> str:
    tool = (name or "").strip()
    slugs = enabled_slugs if enabled_slugs is not None else set()
    if tool in FORBIDDEN_TOOLS:
        raise ToolDenied(
            f"{tool} is off: sandbox network is off; Graph, MCP, generic HTTP, "
            "web_search, fetch_url, and bash_sandbox stay disabled"
        )
    if enabled_slugs is None:
        if tool not in CLOSED_TOOLS:
            raise ToolDenied(f"unknown tool {tool}: sandbox only exposes closed tools")
        return tool
    return assert_closed_tool(tool, slugs)
