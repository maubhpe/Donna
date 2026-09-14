"""Connector kinds. Admin-gated egress; default Off / fail-closed."""

from donna_connectors.policy import (
    ADMIN_GATED_KINDS,
    CATALOG,
    DISABLED_KINDS,
    ConnectorDenied,
    assert_enable_allowed,
    assert_enable_refused,
    assert_endpoint_configured,
    catalog,
    endpoint_from_config,
    is_admin_gated_kind,
    is_disabled_kind,
    parse_config,
)

__all__ = [
    "ADMIN_GATED_KINDS",
    "CATALOG",
    "DISABLED_KINDS",
    "ConnectorDenied",
    "assert_enable_allowed",
    "assert_enable_refused",
    "assert_endpoint_configured",
    "catalog",
    "endpoint_from_config",
    "is_admin_gated_kind",
    "is_disabled_kind",
    "parse_config",
]
