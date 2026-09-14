"""Admin-gated connector policy. Default Off / fail-closed; bash stays out of scope."""

from __future__ import annotations

import json
from typing import Any


class ConnectorDenied(RuntimeError):
    pass


# Kinds Admin may enable when endpoint (and skill) are configured. Default Off.
ADMIN_GATED_KINDS = (
    "graph",
    "mcp",
    "http",
    "web_search",
    "fetch_url",
)

# Back-compat name used by older callers — means "egress kinds", not forever-disabled.
DISABLED_KINDS = ADMIN_GATED_KINDS

CATALOG: tuple[dict[str, str], ...] = (
    {
        "kind": "graph",
        "name": "Microsoft Graph",
        "reason": "Off until Admin enables under System Tools and sets an endpoint.",
    },
    {
        "kind": "mcp",
        "name": "MCP",
        "reason": "Off until Admin enables under System Tools and sets an endpoint.",
    },
    {
        "kind": "http",
        "name": "Generic HTTP",
        "reason": "Off until Admin enables under System Tools and sets an endpoint.",
    },
    {
        "kind": "web_search",
        "name": "Web search",
        "reason": "Off until Admin enables under System Tools and sets an endpoint.",
    },
    {
        "kind": "fetch_url",
        "name": "Fetch URL",
        "reason": "Off until Admin enables under System Tools and sets an endpoint.",
    },
)


def is_admin_gated_kind(kind: str) -> bool:
    return (kind or "").strip().lower() in ADMIN_GATED_KINDS


def is_disabled_kind(kind: str) -> bool:
    """True when kind is an egress connector (historically always-disabled)."""
    return is_admin_gated_kind(kind)


def catalog() -> list[dict[str, Any]]:
    return [
        {
            "kind": item["kind"],
            "name": item["name"],
            "enabled": False,
            "enable_allowed": True,
            "reason": item["reason"],
            "needs_endpoint": True,
        }
        for item in CATALOG
    ]


def parse_config(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def endpoint_from_config(raw: str | None) -> str:
    cfg = parse_config(raw)
    for key in ("endpoint", "base_url", "url", "baseUrl"):
        val = str(cfg.get(key) or "").strip()
        if val:
            return val
    return ""


def assert_endpoint_configured(kind: str, config_json: str | None) -> str:
    endpoint = endpoint_from_config(config_json)
    if not endpoint:
        raise ConnectorDenied(
            f"{kind or 'connector'}: endpoint required — set base URL in Admin "
            "System Tools / connector config before enable or invoke"
        )
    return endpoint


def assert_enable_allowed(kind: str | None = None, *, config_json: str | None = None) -> str:
    """Admin may enable gated kinds only when an endpoint is present."""
    label = (kind or "").strip().lower() or "connector"
    if not is_admin_gated_kind(label):
        raise ConnectorDenied(f"{label}: unknown connector kind")
    return assert_endpoint_configured(label, config_json)


def assert_enable_refused(kind: str | None = None) -> None:
    """Legacy forever-refuse. Kept for callers; prefer assert_enable_allowed."""
    label = (kind or "").strip().lower() or "connector"
    raise ConnectorDenied(
        f"{label}: use Admin System Tools to enable egress connectors with an endpoint. "
        "There is no silent online fallback."
    )
