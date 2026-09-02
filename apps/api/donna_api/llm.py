"""Stream chat via donna_shared.inference. Empty base_url never hits a public host."""

from __future__ import annotations

from collections.abc import Iterator

from donna_shared.egress import EgressDenied, assert_allowed, rewrite_loopback_url
from donna_shared.inference import InferenceNotConfigured, openai_client


def client_at(config: dict, base_url: str, api_key: str):
    if not (base_url or "").strip():
        raise InferenceNotConfigured(
            "no provider configured: inference.base_url is empty; Donna will not call a public model host"
        )
    dest = rewrite_loopback_url(base_url.strip())
    overlay = {
        **config,
        "inference": {
            **(config.get("inference") or {}),
            "base_url": dest,
            "api_key": api_key or "",
            "telemetry": False,
        },
    }
    assert_allowed(dest, overlay)
    return openai_client(overlay)


def _iter_endpoints(base_url: str, api_key: str, model: str, fallback_base_url: str, fallback_api_key: str, fallback_model: str):
    if (base_url or "").strip():
        yield base_url, api_key, model
    if (fallback_base_url or "").strip():
        yield fallback_base_url, fallback_api_key, fallback_model or model


def _fill_estimated_usage(usage_out: dict | None, messages: list[dict], completion_chars: int) -> None:
    if usage_out is None or "prompt_tokens" in usage_out:
        return
    prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)
    usage_out["prompt_tokens"] = max(0, prompt_chars // 4)
    usage_out["completion_tokens"] = max(0, completion_chars // 4)
    usage_out["estimated"] = True


def stream_chat(
    *,
    config: dict,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    fallback_base_url: str = "",
    fallback_api_key: str = "",
    fallback_model: str = "",
    usage_out: dict | None = None,
) -> Iterator[str]:
    endpoints = list(
        _iter_endpoints(base_url, api_key, model, fallback_base_url, fallback_api_key, fallback_model)
    )
    if not endpoints:
        raise InferenceNotConfigured(
            "no provider configured: inference.base_url is empty; Donna will not call a public model host"
        )
    last: Exception | None = None
    for base, key, mdl in endpoints:
        try:
            client = client_at(config, base, key)
            try:
                stream = client.chat.completions.create(
                    model=mdl or "default",
                    messages=messages,
                    stream=True,
                    stream_options={"include_usage": True},
                )
            except Exception:
                stream = client.chat.completions.create(
                    model=mdl or "default",
                    messages=messages,
                    stream=True,
                )
            completion_chars = 0
            for event in stream:
                try:
                    delta = event.choices[0].delta.content or ""
                except Exception:
                    delta = ""
                if delta:
                    completion_chars += len(delta)
                    yield delta
                usage = getattr(event, "usage", None)
                if usage is not None and usage_out is not None:
                    pt = getattr(usage, "prompt_tokens", None)
                    ct = getattr(usage, "completion_tokens", None)
                    if pt is not None or ct is not None:
                        usage_out["prompt_tokens"] = int(pt or 0)
                        usage_out["completion_tokens"] = int(ct or 0)
                        usage_out["estimated"] = False
            _fill_estimated_usage(usage_out, messages, completion_chars)
            return
        except (InferenceNotConfigured, EgressDenied) as exc:
            last = exc
            continue
        except Exception as exc:
            last = RuntimeError(f"model call failed: {exc}")
            continue
    if last:
        raise last


def embed_texts(config: dict, base_url: str, api_key: str, model: str, texts: list[str]) -> list[list[float]]:
    client = client_at(config, base_url, api_key)
    resp = client.embeddings.create(model=model or "default", input=texts)
    return [item.embedding for item in resp.data]


def complete_chat(
    *,
    config: dict,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    fallback_base_url: str = "",
    fallback_api_key: str = "",
    fallback_model: str = "",
    usage_out: dict | None = None,
) -> str:
    return "".join(
        stream_chat(
            config=config,
            base_url=base_url,
            api_key=api_key,
            model=model,
            messages=messages,
            fallback_base_url=fallback_base_url,
            fallback_api_key=fallback_api_key,
            fallback_model=fallback_model,
            usage_out=usage_out,
        )
    )


def provider_pair(db, config: dict, agent) -> tuple[str, str, str, str, str, str]:
    """Resolve primary and fallback endpoints. Both must pass the egress gate later."""
    from donna_api.models import Provider
    from donna_api.security import decrypt_secret

    inf = config.get("inference") or {}
    base = str(inf.get("base_url") or "")
    key = str(inf.get("api_key") or "")
    model = agent.model_name or str(inf.get("chat_model") or "")
    fb_base = fb_key = fb_model = ""
    if agent.provider_id:
        p = db.get(Provider, agent.provider_id)
        if p and p.enabled:
            base = p.base_url or base
            key = decrypt_secret(p.api_key_enc, config) or key
    if agent.fallback_provider_id:
        fp = db.get(Provider, agent.fallback_provider_id)
        if fp and fp.enabled:
            fb_base = fp.base_url
            fb_key = decrypt_secret(fp.api_key_enc, config)
            fb_model = agent.fallback_model_name
    return base, key, model, fb_base, fb_key, fb_model
