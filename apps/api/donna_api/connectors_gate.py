"""Admin-gated connectors. Fresh install cannot call the public web until enabled.

Constitution B / TC2+T3: public-web kinds may be Admin-enabled when an endpoint is
configured and the matching System Tool skill is On. Bash remains forever forbidden.
"""

from __future__ import annotations

from typing import Any

from donna_connectors.policy import (
    ADMIN_GATED_KINDS,
    ConnectorDenied,
    assert_enable_allowed,
    catalog,
    endpoint_from_config,
)
from donna_harness.policy import CONNECTOR_KIND_FOR_TOOL, resolve_tool

PUBLIC_WEB_KINDS = frozenset(ADMIN_GATED_KINDS)


def fresh_install_can_call_public_web() -> bool:
    """Product law: a fresh install never reaches the public web."""
    return False


def connector_kind_for_skill(slug: str) -> str:
    """Map System Tool / skill slug (incl. aliases) to connector kind."""
    tool = resolve_tool((slug or "").strip())
    kind = CONNECTOR_KIND_FOR_TOOL.get(tool) or ""
    if not kind:
        raise ConnectorDenied(
            f"{slug or 'skill'}: not an Admin-gated egress skill "
            "(no connector kind)"
        )
    return kind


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


def _connector_row(db: Any, org_id: str, kind: str) -> Any:
    from donna_api.models import Connector

    if not org_id:
        raise ConnectorDenied(f"{kind}: org required to enable egress tool")
    return (
        db.query(Connector)
        .filter(Connector.org_id == org_id, Connector.kind == kind)
        .first()
    )


def assert_egress_skill_endpoint(db: Any, org_id: str, slug: str) -> Any:
    """Fail closed: Admin must name an endpoint on the matching connector before enable."""
    kind = connector_kind_for_skill(slug)
    row = _connector_row(db, org_id, kind)
    if row is None:
        raise ConnectorDenied(
            f"{slug}: no {kind} connector row — re-seed connectors, then set an endpoint "
            "under System Tools before enabling"
        )
    assert_enable_allowed(kind, config_json=row.config_json)
    return row


def sync_connector_on_skill_enable(db: Any, org_id: str, slug: str) -> Any:
    """Require endpoint, then mark the matching connector enabled (System Tools On)."""
    row = assert_egress_skill_endpoint(db, org_id, slug)
    row.enabled = True
    return row


def sync_connector_on_skill_disable(db: Any, org_id: str, slug: str) -> Any | None:
    """When an egress System Tool is turned Off, disable its connector too."""
    try:
        kind = connector_kind_for_skill(slug)
    except ConnectorDenied:
        return None
    row = _connector_row(db, org_id, kind)
    if row is None:
        return None
    row.enabled = False
    return row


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
