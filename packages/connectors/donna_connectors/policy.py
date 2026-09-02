"""Fail-closed connector policy. No silent online fallback."""

from __future__ import annotations

from typing import Any


class ConnectorDenied(RuntimeError):
    pass


DISABLED_KINDS = (
    "graph",
    "mcp",
    "http",
    "web_search",
    "fetch_url",
)

CATALOG: tuple[dict[str, str], ...] = (
    {
        "kind": "graph",
        "name": "Microsoft Graph",
        "reason": "Microsoft Graph stays off. No Microsoft 365 cloud calls.",
    },
    {
        "kind": "mcp",
        "name": "MCP",
        "reason": "MCP stays off. No remote tool servers.",
    },
    {
        "kind": "http",
        "name": "Generic HTTP",
        "reason": "Generic HTTP stays off. No silent online fallback.",
    },
    {
        "kind": "web_search",
        "name": "Web search",
        "reason": "web_search stays off until a later admin-gated phase.",
    },
    {
        "kind": "fetch_url",
        "name": "Fetch URL",
        "reason": "fetch_url stays off. No outbound URL fetch.",
    },
)

_REFUSE = (
    "Graph, MCP, generic HTTP, web_search, and fetch_url stay off. "
    "Admin cannot enable them. There is no silent online fallback."
)


def is_disabled_kind(kind: str) -> bool:
    return (kind or "").strip().lower() in DISABLED_KINDS


def catalog() -> list[dict[str, Any]]:
    return [
        {
            "kind": item["kind"],
            "name": item["name"],
            "enabled": False,
            "enable_allowed": False,
            "reason": item["reason"],
        }
        for item in CATALOG
    ]


def assert_enable_refused(kind: str | None = None) -> None:
    label = (kind or "").strip().lower() or "connector"
    raise ConnectorDenied(f"{label}: {_REFUSE}")
