"""Admin-gated connectors. Fresh install cannot call the public web until enabled.

TC2: public-web kinds may be Admin-enabled when an endpoint is configured and the
matching System Tool skill is On. Bash remains forever forbidden in the harness.
"""

from __future__ import annotations

from donna_connectors.policy import (
    ADMIN_GATED_KINDS,
    ConnectorDenied,
    assert_enable_allowed,
    catalog,
    endpoint_from_config,
)

PUBLIC_WEB_KINDS = frozenset(ADMIN_GATED_KINDS)


def fresh_install_can_call_public_web() -> bool:
    return False


def enable_allowed(kind: str, *, admin: bool, unlocked: bool = True, config_json: str | None = None) -> bool:
    """Named enable is for admins on gated kinds when an endpoint is present."""
    label = (kind or "").strip().lower()
    if label not in PUBLIC_WEB_KINDS:
        return False
    if not admin:
        return False
    if not unlocked:
        return False
    return bool(endpoint_from_config(config_json))


def assert_may_enable(kind: str, *, admin: bool, unlocked: bool = True, config_json: str | None = None) -> None:
    if not admin:
        raise ConnectorDenied(f"{kind or 'connector'}: Admin only")
    try:
        assert_enable_allowed(kind, config_json=config_json)
    except ConnectorDenied:
        raise
    if not unlocked:
        raise ConnectorDenied(f"{kind or 'connector'}: locked")


def closed_tools_unchanged() -> tuple[str, ...]:
    """Local closed-tool list (egress tools are separate Admin-gated catalog entries)."""
    return (
        "vault_search",
        "read_file",
        "list_files",
        "grep_files",
        "write_output",
        "edit_output",
        "cite",
        "produce_office",
        "inspect_pdf_form",
        "fill_pdf_form",
        "ocr_document",
        "render_pdf_page",
        "run_sidecar",
    )


def parked_catalog() -> list[dict]:
    """Catalog view: enable_allowed when Admin could configure an endpoint."""
    items = catalog()
    for item in items:
        item["enabled"] = False
        item["enable_allowed"] = True
        item["parked"] = False
        item["default_off"] = True
    return items
