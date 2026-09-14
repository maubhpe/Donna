"""Stream chat via donna_shared gateway + inference. Empty base_url never hits a public host."""

from __future__ import annotations

from collections.abc import Iterator

from donna_shared.egress import EgressDenied
from donna_shared.gateway import assert_gateway_endpoint, resolve_route
from donna_shared.inference import InferenceNotConfigured, openai_client


def client_at(config: dict, base_url: str, api_key: str):
    """Build an OpenAI-compatible client after loopback rewrite + fail-closed egress."""
    dest = assert_gateway_endpoint(base_url, config)
    overlay = {
        **config,
        "inference": {
            **(config.get("inference") or {}),
            "base_url": dest,
            "api_key": api_key or "",
            "telemetry": False,
        },
    }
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
    task_class: str = "chat",
) -> Iterator[str]:
    """Stream a chat completion. Primary and fallback both pass the gateway egress gate."""
    endpoints = list(
        _iter_endpoints(base_url, api_key, model, fallback_base_url, fallback_api_key, fallback_model)
    )
    if not endpoints:
        try:
            route = resolve_route(config, task_class or "chat", require_configured=True)
        except InferenceNotConfigured:
            raise InferenceNotConfigured(
                "no provider configured: inference.base_url is empty; Donna will not call a public model host"
            ) from None
        endpoints = [(route.base_url, route.api_key, route.model_id or model)]
        if usage_out is not None:
            usage_out.setdefault("route_id", route.route_id)
            usage_out.setdefault("model_id", route.model_id)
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
    if not (base_url or "").strip():
        route = resolve_route(config, "embed", model_override=model, require_configured=True)
        base_url, api_key, model = route.base_url, route.api_key or api_key, route.model_id or model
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
    task_class: str = "chat",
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
            task_class=task_class,
        )
    )


def _normalize_tool_calls(raw: object) -> list[dict]:
    calls: list[dict] = []
    if not raw:
        return calls
    for i, item in enumerate(raw if isinstance(raw, list) else []):
        fn = getattr(item, "function", None)
        if fn is None and isinstance(item, dict):
            fn = item.get("function") if isinstance(item.get("function"), dict) else item
            name = str((fn or {}).get("name") or item.get("name") or "")
            args = (fn or {}).get("arguments") if fn else item.get("arguments")
            cid = str(item.get("id") or f"call_{i}")
        else:
            name = str(getattr(fn, "name", None) or getattr(item, "name", "") or "")
            args = getattr(fn, "arguments", None) if fn is not None else getattr(item, "arguments", None)
            cid = str(getattr(item, "id", "") or f"call_{i}")
        if isinstance(args, str):
            import json

            try:
                args = json.loads(args or "{}")
            except json.JSONDecodeError:
                args = {"_raw": args}
        if not isinstance(args, dict):
            args = {}
        calls.append({"id": cid, "name": name, "arguments": args})
    return calls


def complete_chat_tools(
    *,
    config: dict,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    tools: list[dict] | None = None,
    fallback_base_url: str = "",
    fallback_api_key: str = "",
    fallback_model: str = "",
    usage_out: dict | None = None,
    task_class: str = "chat",
) -> dict:
    """Non-streaming completion that may return tool_calls.

    Aimed at local OpenAI-compatible servers (Ollama /v1, vLLM, MLIS).
    Same fail-closed egress as complete_chat. Never defaults to a public host.
    """
    endpoints = list(
        _iter_endpoints(base_url, api_key, model, fallback_base_url, fallback_api_key, fallback_model)
    )
    if not endpoints:
        try:
            route = resolve_route(config, task_class or "chat", require_configured=True)
        except InferenceNotConfigured:
            raise InferenceNotConfigured(
                "no provider configured: inference.base_url is empty; Donna will not call a public model host"
            ) from None
        endpoints = [(route.base_url, route.api_key, route.model_id or model)]
        if usage_out is not None:
            usage_out.setdefault("route_id", route.route_id)
            usage_out.setdefault("model_id", route.model_id)
    last: Exception | None = None
    for base, key, mdl in endpoints:
        try:
            client = client_at(config, base, key)
            kwargs: dict = {"model": mdl or "default", "messages": messages}
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = "auto"
            try:
                resp = client.chat.completions.create(**kwargs)
            except Exception:
                kwargs.pop("tool_choice", None)
                if tools:
                    try:
                        resp = client.chat.completions.create(**kwargs)
                    except Exception:
                        kwargs.pop("tools", None)
                        resp = client.chat.completions.create(**kwargs)
                else:
                    raise
            msg = resp.choices[0].message
            content = getattr(msg, "content", None) or ""
            calls = _normalize_tool_calls(getattr(msg, "tool_calls", None))
            usage = getattr(resp, "usage", None)
            if usage is not None and usage_out is not None:
                pt = getattr(usage, "prompt_tokens", None)
                ct = getattr(usage, "completion_tokens", None)
                if pt is not None or ct is not None:
                    usage_out["prompt_tokens"] = int(pt or 0)
                    usage_out["completion_tokens"] = int(ct or 0)
                    usage_out["estimated"] = False
            _fill_estimated_usage(usage_out, messages, len(content or ""))
            return {"content": content or "", "tool_calls": calls}
        except (InferenceNotConfigured, EgressDenied) as exc:
            last = exc
            continue
        except Exception as exc:
            last = RuntimeError(f"model call failed: {exc}")
            continue
    if last:
        raise last
    return {"content": "", "tool_calls": []}


def provider_pair(
    db,
    config: dict,
    agent,
    *,
    model_override: str = "",
    provider_id_override: str = "",
) -> tuple[str, str, str, str, str, str]:
    """Resolve primary and fallback endpoints. Both must pass the egress gate later.

    Optional ``model_override`` / ``provider_id_override`` apply a per-turn LA
    lawyer selection without mutating the agent binding (Worker/Embedder unchanged).
    """
    from donna_api.models import Provider
    from donna_api.security import decrypt_secret

    inf = config.get("inference") or {}
    base = str(inf.get("base_url") or "")
    key = str(inf.get("api_key") or "")
    model = (model_override or "").strip() or agent.model_name or str(inf.get("chat_model") or "")
    fb_base = fb_key = fb_model = ""
    primary_id = (provider_id_override or "").strip() or getattr(agent, "provider_id", None)
    if primary_id:
        p = db.get(Provider, primary_id)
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


def resolve_task_route(config: dict, task_class: str, *, model: str = "", base_url: str = "", api_key: str = ""):
    """Public helper: resolve a LiteLLM-class task-class route (fail-closed)."""
    return resolve_route(
        config,
        task_class,
        model_override=model,
        base_url_override=base_url,
        api_key_override=api_key,
        require_configured=True,
    )
