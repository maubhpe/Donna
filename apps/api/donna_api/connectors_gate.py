"""Admin-gated connectors. Fresh install cannot call the public web.

Parked means: catalog exists, every kind starts disabled, and public-web
kinds (web_search, fetch_url, graph, mcp, http) stay refused even after
an admin toggle. A later operator can unlock a named *local* kind only.
"""

from __future__ import annotations

from donna_connectors.policy import DISABLED_KINDS, ConnectorDenied, catalog

PUBLIC_WEB_KINDS = frozenset(DISABLED_KINDS)


def fresh_install_can_call_public_web() -> bool:
    return False


def enable_allowed(kind: str, *, admin: bool, unlocked: bool = False) -> bool:
    """Named enable is only for admins, only when unlocked, never for public web."""
    label = (kind or "").strip().lower()
    if label in PUBLIC_WEB_KINDS:
        return False
    return bool(admin and unlocked)


def assert_may_enable(kind: str, *, admin: bool, unlocked: bool = False) -> None:
    if not enable_allowed(kind, admin=admin, unlocked=unlocked):
        raise ConnectorDenied(
            f"{kind or 'connector'}: parked. Fresh install cannot call the public web. "
            "Admin unlock does not enable graph/mcp/http/web_search/fetch_url."
        )


def closed_tools_unchanged() -> tuple[str, ...]:
    """Assistant closed-tool list must not gain web_search/bash/mcp from this phase."""
    return (
        "vault_search",
        "read_file",
        "list_files",
        "grep_files",
        "write_output",
        "edit_output",
        "cite",
    )


def parked_catalog() -> list[dict]:
    items = catalog()
    for item in items:
        item["enabled"] = False
        item["enable_allowed"] = False
        item["parked"] = True
    return items
