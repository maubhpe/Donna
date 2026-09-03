"""Load donna.yaml from DONNA_CONFIG or config/donna.yaml. Env overlays 1:1."""

from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


class ConfigError(RuntimeError):
    pass


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _parse_scalar(raw: str, current: Any) -> Any:
    if isinstance(current, bool) or raw.lower() in _TRUE | _FALSE:
        return raw.lower() in _TRUE
    if isinstance(current, int) and not isinstance(current, bool):
        try:
            return int(raw)
        except ValueError:
            return raw
    if isinstance(current, float):
        try:
            return float(raw)
        except ValueError:
            return raw
    if isinstance(current, list):
        if not raw.strip():
            return []
        return [item.strip() for item in raw.split(",") if item.strip()]
    return raw


def _env_lookup(prefix: str) -> str | None:
    if prefix in os.environ:
        return os.environ[prefix]
    donna_key = f"DONNA_{prefix}"
    if donna_key in os.environ:
        return os.environ[donna_key]
    return None


def _apply_env(obj: Any, prefix: str) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            env_key = f"{prefix}__{key.upper()}" if prefix else key.upper()
            out[key] = _apply_env(value, env_key)
        return out
    env_val = _env_lookup(prefix)
    if env_val is None:
        return obj
    return _parse_scalar(env_val, obj)


def _find_config_path() -> Path:
    explicit = os.environ.get("DONNA_CONFIG", "").strip()
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ConfigError(f"DONNA_CONFIG does not point to a file: {explicit}")
        return path
    here = Path.cwd() / "config" / "donna.yaml"
    if here.is_file():
        return here
    raise ConfigError(
        "Set DONNA_CONFIG to a donna.yaml file or place config/donna.yaml in the working directory."
    )



def apply_pcai_overlays(cfg: dict[str, Any]) -> dict[str, Any]:
    """Map native PCAI MLIS / Knowledge Bases / object storage onto inference, vector, s3.

    Only fills empty fields. Does not enable public endpoints. S3 here is
    S3-compatible object storage (platform or MinIO), not AWS.
    """
    pcai = cfg.get("pcai") or {}
    if not pcai.get("enabled"):
        return cfg
    mlis = pcai.get("mlis") or {}
    inf = dict(cfg.get("inference") or {})
    if str(mlis.get("base_url") or "").strip() and not str(inf.get("base_url") or "").strip():
        inf["base_url"] = str(mlis.get("base_url") or "").strip()
        if mlis.get("model") and not inf.get("chat_model"):
            inf["chat_model"] = str(mlis.get("model") or "")
        cfg["inference"] = inf
    kb = pcai.get("knowledge_base") or {}
    vec = dict(cfg.get("vector") or {})
    if str(kb.get("endpoint") or "").strip() and not str(vec.get("endpoint") or "").strip():
        vec["endpoint"] = str(kb.get("endpoint") or "").strip()
        if kb.get("collection"):
            vec["collection"] = str(kb.get("collection") or vec.get("collection") or "")
        cfg["vector"] = vec
    obj = pcai.get("object_storage") or {}
    s3 = dict(cfg.get("s3") or {})
    if str(obj.get("endpoint") or "").strip() and not str(s3.get("endpoint") or "").strip():
        s3["endpoint"] = str(obj.get("endpoint") or "").strip()
        if obj.get("bucket"):
            s3["bucket"] = str(obj.get("bucket") or s3.get("bucket") or "")
        cfg["s3"] = s3
    return cfg


def load_config() -> dict[str, Any]:
    path = _find_config_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Unable to read config: {path}") from exc
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise ConfigError("Config root must be a mapping")
    cfg = _apply_env(deepcopy(data), "")
    _validate(cfg)
    apply_pcai_overlays(cfg)
    return cfg


def _validate(cfg: dict[str, Any]) -> None:
    required = (
        "app",
        "paths",
        "postgres",
        "redis",
        "s3",
        "vector",
        "inference",
        "auth",
        "egress",
        "pcai",
    )
    missing = [key for key in required if key not in cfg]
    if missing:
        raise ConfigError(f"Config missing key groups: {', '.join(missing)}")
    inference = cfg.get("inference") or {}
    base = str(inference.get("base_url") or "").strip()
    inference["base_url"] = base
    # LiteLLM-class task routes (cw-3). Missing routes → empty map (fail closed at resolve).
    routes = inference.get("routes")
    if routes is None:
        inference["routes"] = {}
    elif not isinstance(routes, dict):
        raise ConfigError("inference.routes must be a mapping of task_class → model or {model, base_url}")
    else:
        cleaned = {}
        for key, val in routes.items():
            k = str(key or "").strip().lower()
            if not k:
                continue
            if isinstance(val, str):
                cleaned[k] = val.strip()
            elif isinstance(val, dict):
                cleaned[k] = {
                    "model": str(val.get("model") or "").strip(),
                    "base_url": str(val.get("base_url") or "").strip(),
                    "api_key": str(val.get("api_key") or "").strip(),
                }
            else:
                raise ConfigError(f"inference.routes.{k} must be a string model id or a mapping")
        inference["routes"] = cleaned
    egress = cfg.get("egress") or {}
    if "allowlist" not in egress or not isinstance(egress.get("allowlist"), list):
        raise ConfigError("egress.allowlist must be a list (fail-closed)")
    if "allow_public_endpoints" not in egress:
        egress["allow_public_endpoints"] = False
    network_alias = os.environ.get("NETWORK_MODE") or os.environ.get("DONNA_NETWORK_MODE")
    if network_alias:
        egress["network_mode"] = network_alias
    if not egress.get("network_mode"):
        egress["network_mode"] = "private"
    cfg["egress"] = egress
    cfg["inference"] = inference


def public_url(cfg: dict[str, Any]) -> str:
    app = cfg.get("app") or {}
    explicit = str(app.get("public_url") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    bind = str(app.get("bind") or "").strip()
    port = app.get("web_port")
    if not bind or port is None:
        raise ConfigError("app.bind and app.web_port are required when app.public_url is empty")
    return f"http://{bind}:{port}"


def api_url(cfg: dict[str, Any]) -> str:
    app = cfg.get("app") or {}
    bind = str(app.get("bind") or "").strip()
    port = app.get("api_port")
    if not bind or port is None:
        raise ConfigError("app.bind and app.api_port are required")
    return f"http://{bind}:{port}"


DEFAULT_NATIVE_BIND = "127.0.0.1"


def listen_host(cfg: dict[str, Any] | None = None) -> str:
    """Process listen address for python -m / install.sh / containers.

    Order: DONNA_CONTAINER_BIND, APP__BIND / DONNA_APP__BIND, config app.bind,
    then 127.0.0.1. Never default to 0.0.0.0 on the host.

    Compose/Helm set DONNA_CONTAINER_BIND=0.0.0.0 *inside* the container so
    Docker/K8s port mapping works. Host publish stays app.bind / APP__BIND.
    """
    env_bind = (
        os.environ.get("DONNA_CONTAINER_BIND")
        or os.environ.get("APP__BIND")
        or os.environ.get("DONNA_APP__BIND")
        or ""
    ).strip()
    if env_bind:
        return env_bind
    if cfg is None:
        try:
            cfg = load_config()
        except ConfigError:
            cfg = {}
    bind = str((cfg.get("app") or {}).get("bind") or "").strip()
    return bind or DEFAULT_NATIVE_BIND
