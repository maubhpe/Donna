"""Live Admin overlays and Discover policy for Admin-configured providers."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from donna_shared.egress import EgressDenied, assert_inference_endpoint


def overlay_live_settings(config: dict[str, Any], db: Any | None) -> dict[str, Any]:
    """After first boot, Admin-written SystemSetting rows overlay donna.yaml."""
    out = deepcopy(config)
    if db is None:
        return out
    from donna_api.models import SystemSetting

    row = db.get(SystemSetting, "egress")
    if row and row.value:
        try:
            overlay = json.loads(row.value)
        except json.JSONDecodeError:
            overlay = None
        if isinstance(overlay, dict):
            egress = dict(out.get("egress") or {})
            if isinstance(overlay.get("allowlist"), list):
                egress["allowlist"] = [str(x) for x in overlay["allowlist"]]
            if "allow_public_endpoints" in overlay:
                egress["allow_public_endpoints"] = bool(overlay["allow_public_endpoints"])
            if overlay.get("network_mode"):
                egress["network_mode"] = str(overlay["network_mode"])
            out["egress"] = egress
    extra = db.get(SystemSetting, "settings")
    if extra and extra.value:
        try:
            blob = json.loads(extra.value)
        except json.JSONDecodeError:
            blob = None
        if isinstance(blob, dict):
            db_map = dict(out.get("system") or {})
            db_map.update({str(k): str(v) for k, v in blob.items()})
            out["system"] = db_map
    return out


def assert_discover_destination(base_url: str, config: dict) -> str:
    """Discover/test Admin provider URLs (same inference gate as gateway).

    Empty refused. Public IP:port / hostname allowed for Admin-configured
    providers; private destinations still require egress.allowlist. No silent
    vendor default when URL is empty.
    """
    if not (base_url or "").strip():
        raise EgressDenied("no provider configured")
    return assert_inference_endpoint(base_url, config)
