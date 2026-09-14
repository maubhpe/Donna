"""LiteLLM-class local gateway: task-class routes over a configured base_url.

Donna does not vendor LiteLLM and never defaults to a public OpenAI host.
Empty / misconfigured providers stay fail-closed. All destinations pass
egress (assert_inference_endpoint) after loopback rewrite.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from donna_shared.egress import assert_inference_endpoint, rewrite_loopback_url
from donna_shared.inference import InferenceNotConfigured, gated_inference_url

# Product task classes for routing (cw-3). Ids only — not display labels.
TASK_CLASSES = frozenset(
    {
        "chat",
        "plan",
        "embed",
        "extract",
        "draft",
        "review",
        "research",
        "coordinate",
    }
)

# Map specialist worker_type → task class for journal / routing tags.
WORKER_TO_TASK_CLASS = {
    "retriever": "extract",
    "reviewer": "review",
    "drafter": "draft",
    "researcher": "research",
    "chief_of_staff": "plan",
}


@dataclass(frozen=True)
class RouteResolution:
    """Resolved gateway route. Tags are ids only (no prompts / secrets)."""

    task_class: str
    route_id: str
    model_id: str
    base_url: str
    api_key: str

    def journal_tags(self) -> dict[str, str]:
        return {
            "model_id": self.model_id or "",
            "route_id": self.route_id or "",
        }


def normalize_task_class(raw: str) -> str:
    key = (raw or "").strip().lower().replace("-", "_")
    if key in WORKER_TO_TASK_CLASS:
        return WORKER_TO_TASK_CLASS[key]
    if key in TASK_CLASSES:
        return key
    # Unknown → chat (still gated by base_url; never invents a host).
    return "chat"


def task_class_for_worker(worker_type: str) -> str:
    return normalize_task_class(worker_type)


def _route_entry(inference: dict[str, Any], task_class: str) -> dict[str, Any]:
    routes = inference.get("routes")
    if not isinstance(routes, dict):
        return {}
    raw = routes.get(task_class)
    if raw is None:
        return {}
    if isinstance(raw, str):
        return {"model": raw.strip()} if raw.strip() else {}
    if isinstance(raw, dict):
        out: dict[str, Any] = {}
        if raw.get("model") is not None:
            out["model"] = str(raw.get("model") or "").strip()
        if raw.get("base_url") is not None:
            out["base_url"] = str(raw.get("base_url") or "").strip()
        if raw.get("api_key") is not None:
            out["api_key"] = str(raw.get("api_key") or "").strip()
        return out
    return {}


def _default_model(inference: dict[str, Any], task_class: str) -> str:
    if task_class == "embed":
        return str(inference.get("embed_model") or "").strip()
    return str(inference.get("chat_model") or inference.get("model") or "").strip()


def resolve_route(
    cfg: dict[str, Any],
    task_class: str,
    *,
    model_override: str = "",
    base_url_override: str = "",
    api_key_override: str = "",
    require_configured: bool = True,
) -> RouteResolution:
    """Resolve a task-class route against config. Fail-closed when unconfigured.

    Order for base_url: override → per-route → inference.base_url.
    Empty base_url raises InferenceNotConfigured (no public vendor default).
    Post-rewrite host is assert_inference_endpoint before return.
    """
    tc = normalize_task_class(task_class)
    inference = cfg.get("inference") or {}
    entry = _route_entry(inference, tc)

    base_url = (
        str(base_url_override or "").strip()
        or str(entry.get("base_url") or "").strip()
        or str(inference.get("base_url") or "").strip()
    )
    api_key = (
        str(api_key_override or "").strip()
        or str(entry.get("api_key") or "").strip()
        or str(inference.get("api_key") or "").strip()
    )
    model_id = (
        str(model_override or "").strip()
        or str(entry.get("model") or "").strip()
        or _default_model(inference, tc)
    )

    if require_configured and not base_url:
        raise InferenceNotConfigured(
            "no provider configured: inference.base_url is empty; "
            "Donna will not call a public model host"
        )

    if base_url:
        # Rewrite loopback for Docker, then gate the *post-rewrite* host.
        rewritten = rewrite_loopback_url(base_url)
        gated_inference_url(rewritten, cfg)
        base_url = rewritten

    return RouteResolution(
        task_class=tc,
        route_id=tc,
        model_id=model_id,
        base_url=base_url,
        api_key=api_key,
    )


def assert_gateway_endpoint(url: str, cfg: dict[str, Any]) -> str:
    """Gate a provider URL: rewrite loopback, then assert_inference_endpoint.

    Admin-configured public IP:port / http(s) hosts are allowed. Empty stays
    fail-closed (no silent OpenAI default).
    """
    text = str(url or "").strip()
    if not text:
        raise InferenceNotConfigured(
            "no provider configured: empty base_url; Donna will not call a public model host"
        )
    rewritten = rewrite_loopback_url(text)
    assert_inference_endpoint(rewritten, cfg)
    return rewritten
