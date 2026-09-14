"""OpenAI-compatible client. Never default to a public vendor host."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

from donna_shared.egress import assert_inference_endpoint


class InferenceNotConfigured(RuntimeError):
    pass


_VENDOR_DEFAULT_HOST = "api.openai.com"


def _disable_sdk_telemetry() -> None:
    os.environ.setdefault("OPENAI_LOG", "warning")
    os.environ["OPENAI_TELEMETRY"] = "0"
    os.environ["OPENAI_SDK_TELEMETRY"] = "0"


def gated_inference_url(url: str, cfg: dict[str, Any]) -> str:
    """Primary and per-route / fallback URLs use the inference endpoint gate.

    Empty URLs are refused (no silent public vendor default). Admin-configured
    public IP:port / hostname base_url is allowed via assert_inference_endpoint;
    general egress (assert_allowed) stays fail-closed for other outbound paths.
    """
    base_url = str(url or "").strip()
    if not base_url:
        raise InferenceNotConfigured(
            "inference.base_url is empty; refusing to construct a client that would use a vendor default"
        )
    assert_inference_endpoint(base_url, cfg)
    return base_url


def _build_sdk(*, base_url: str, api_key: str, timeout: float):
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise InferenceNotConfigured("openai package is not installed") from exc
    return OpenAI(base_url=base_url, api_key=api_key, timeout=timeout)


def _host_of(url: str) -> str:
    text = (url or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    return (urlparse(text).hostname or "").strip().lower().rstrip(".")


def openai_client(cfg: dict[str, Any]):
    """Construct an official OpenAI SDK client pointed only at config base_url.

    The SDK defaults to a public vendor host when base_url is omitted. Donna
    never omits it: empty config is an error, and the constructed client's
    resolved host must not become a vendor host that was not configured.
    Per-agent / per-route fallback must call gated_inference_url / openai_client
    with the same cfg so empty URLs stay fail-closed (no vendor default).
    """
    inference = cfg.get("inference") or {}
    base_url = gated_inference_url(str(inference.get("base_url") or ""), cfg)
    if bool(inference.get("telemetry")):
        raise InferenceNotConfigured(
            "inference.telemetry must stay false; vendor telemetry is not enabled"
        )
    _disable_sdk_telemetry()

    timeout = inference.get("timeout_s") or 120
    api_key = str(inference.get("api_key") or "").strip() or "not-configured"
    normalized = base_url.rstrip("/") + "/"
    client = _build_sdk(base_url=normalized, api_key=api_key, timeout=timeout)
    resolved = str(getattr(client, "base_url", "") or "")
    resolved_host = _host_of(resolved)
    configured_host = _host_of(base_url)
    if resolved_host == _VENDOR_DEFAULT_HOST and configured_host != _VENDOR_DEFAULT_HOST:
        raise InferenceNotConfigured(
            "OpenAI SDK resolved a public vendor host that was not configured; aborting"
        )
    return client
