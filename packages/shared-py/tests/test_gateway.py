"""cw-3 LiteLLM-class gateway: task routes, fail-closed, post-rewrite egress."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from donna_shared.egress import EgressDenied  # noqa: E402
from donna_shared.gateway import (  # noqa: E402
    assert_gateway_endpoint,
    normalize_task_class,
    resolve_route,
    task_class_for_worker,
)
from donna_shared.inference import InferenceNotConfigured, gated_inference_url, openai_client  # noqa: E402


def _cfg(base_url="", allow_public=False, allowlist=None, chat_model="", routes=None, telemetry=False):
    return {
        "inference": {
            "base_url": base_url,
            "api_key": "",
            "chat_model": chat_model,
            "embed_model": "",
            "telemetry": telemetry,
            "timeout_s": 5,
            "routes": routes or {},
        },
        "egress": {
            "allow_public_endpoints": allow_public,
            "network_mode": "private",
            "allowlist": list(allowlist or ["127.0.0.1", "localhost", "vllm"]),
        },
    }


def test_empty_base_url_fail_closed():
    with pytest.raises(InferenceNotConfigured, match="empty"):
        resolve_route(_cfg(base_url=""), "chat", require_configured=True)
    with pytest.raises(InferenceNotConfigured, match="empty"):
        openai_client(_cfg(base_url=""))
    with pytest.raises(InferenceNotConfigured, match="empty"):
        gated_inference_url("", _cfg())
    with pytest.raises(InferenceNotConfigured, match="empty"):
        assert_gateway_endpoint("", _cfg())


def test_task_class_routes_model_ids():
    cfg = _cfg(
        base_url="http://vllm:8000/v1",
        chat_model="default-chat",
        routes={"draft": "small-draft", "plan": {"model": "reasoner"}},
    )
    chat = resolve_route(cfg, "chat")
    assert chat.route_id == "chat"
    assert chat.model_id == "default-chat"
    assert "vllm" in chat.base_url

    draft = resolve_route(cfg, "drafter")  # worker alias
    assert draft.task_class == "draft"
    assert draft.route_id == "draft"
    assert draft.model_id == "small-draft"

    plan = resolve_route(cfg, "plan")
    assert plan.model_id == "reasoner"
    assert plan.journal_tags() == {"model_id": "reasoner", "route_id": "plan"}


def test_no_public_openai_default(monkeypatch):
    def fake_sdk(*, base_url, api_key, timeout):
        return SimpleNamespace(base_url="https://api.openai.com/v1/")

    monkeypatch.setattr("donna_shared.inference._build_sdk", fake_sdk)
    cfg = _cfg(base_url="http://vllm:8000/v1", allowlist=["vllm"])
    with pytest.raises(InferenceNotConfigured, match="vendor host"):
        openai_client(cfg)


def test_general_egress_still_denies_public_without_flag():
    """assert_allowed (S3/vector/etc.) stays fail-closed; inference gate is separate."""
    from donna_shared.egress import assert_allowed, assert_inference_endpoint

    cfg = _cfg(base_url="https://api.openai.com/v1", allowlist=["api.openai.com"], allow_public=False)
    with pytest.raises(EgressDenied, match="allow_public_endpoints"):
        assert_allowed("https://api.openai.com/v1", cfg)
    # Admin-configured inference/provider URL may be a public host or IP:port.
    assert assert_inference_endpoint("https://api.openai.com/v1", cfg) == "api.openai.com"
    route = resolve_route(cfg, "chat")
    assert "api.openai.com" in route.base_url


def test_public_ip_port_allowed_for_providers():
    cfg = _cfg(base_url="http://1.2.3.4:8080/v1", allow_public=False, allowlist=["127.0.0.1", "localhost"])
    route = resolve_route(cfg, "chat")
    assert route.base_url.startswith("http://1.2.3.4:8080")
    dest = assert_gateway_endpoint("http://1.2.3.4:8080/v1", cfg)
    assert "1.2.3.4" in dest
    assert gated_inference_url("http://1.2.3.4:8080/v1", cfg) == "http://1.2.3.4:8080/v1"


def test_post_rewrite_assert_allowed(monkeypatch):
    class _FakePath:
        def __init__(self, *args, **kwargs):
            pass

        def exists(self):
            return True

    monkeypatch.setattr("donna_shared.egress.Path", _FakePath)
    # Inside "docker": localhost → host.docker.internal must still pass when localhost allowlisted.
    cfg = _cfg(allowlist=["localhost", "127.0.0.1"])
    dest = assert_gateway_endpoint("http://localhost:8000/v1", cfg)
    assert "host.docker.internal" in dest
    # Private / single-label not on allowlist still denied (inference gate keeps SSRF closed).
    with pytest.raises(EgressDenied):
        assert_gateway_endpoint("http://not-allowlisted:8000/v1", cfg)
    with pytest.raises(EgressDenied):
        assert_gateway_endpoint("http://10.9.9.9:8000/v1", cfg)


def test_worker_task_class_map():
    assert task_class_for_worker("drafter") == "draft"
    assert task_class_for_worker("reviewer") == "review"
    assert normalize_task_class("CHAT") == "chat"


def test_require_configured_false_still_tags():
    route = resolve_route(_cfg(base_url="", chat_model="local-x"), "research", require_configured=False)
    assert route.base_url == ""
    assert route.model_id == "local-x"
    assert route.route_id == "research"
