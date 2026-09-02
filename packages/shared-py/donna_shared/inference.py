"""OpenAI-compatible client. Never default to a public vendor host."""

from __future__ import annotations

import os
from typing import Any

from donna_shared.egress import assert_allowed


class InferenceNotConfigured(RuntimeError):
    pass


_VENDOR_DEFAULT_HOST = "api.openai.com"


def _disable_sdk_telemetry() -> None:
    os.environ.setdefault("OPENAI_LOG", "warning")
    os.environ["OPENAI_TELEMETRY"] = "0"
    os.environ["OPENAI_SDK_TELEMETRY"] = "0"


def openai_client(cfg: dict[str, Any]):
    """Construct an official OpenAI SDK client pointed only at config base_url.

    The SDK defaults to a public vendor host when base_url is omitted. Donna
    never omits it: empty config is an error, and the constructed client's
    base_url must match the configured value.
    """
    inference = cfg.get("inference") or {}
    base_url = str(inference.get("base_url") or "").strip()
    if not base_url:
        raise InferenceNotConfigured(
            "inference.base_url is empty; refusing to construct a client that would use a vendor default"
        )
    assert_allowed(base_url, cfg)
    if bool(inference.get("telemetry")):
        raise InferenceNotConfigured(
            "inference.telemetry must stay false; vendor telemetry is not enabled"
        )
    _disable_sdk_telemetry()
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise InferenceNotConfigured("openai package is not installed") from exc

    timeout = inference.get("timeout_s") or 120
    api_key = str(inference.get("api_key") or "").strip() or "not-configured"
    normalized = base_url.rstrip("/") + "/"
    client = OpenAI(base_url=normalized, api_key=api_key, timeout=timeout)
    resolved = str(getattr(client, "base_url", "") or "").lower()
    configured_host = base_url.lower()
    if _VENDOR_DEFAULT_HOST in resolved and _VENDOR_DEFAULT_HOST not in configured_host:
        raise InferenceNotConfigured("OpenAI SDK resolved a public vendor host; aborting")
    return client
