"""Helpers over donna_shared.config. No hardcoded hosts."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from donna_shared.config import load_config


def cfg() -> dict[str, Any]:
    return load_config()


def data_dir(config: dict[str, Any] | None = None) -> Path:
    config = config or cfg()
    raw = str((config.get("paths") or {}).get("data") or "./data")
    path = Path(raw)
    if not path.is_absolute():
        path = Path.cwd() / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def postgres_url(config: dict[str, Any] | None = None) -> str:
    config = config or cfg()
    pg = config.get("postgres") or {}
    dsn = str(pg.get("dsn") or "").strip()
    if dsn:
        return dsn
    host = str(pg.get("host") or "").strip()
    if not host or host == "sqlite":
        return f"sqlite:///{(data_dir(config) / 'donna.sqlite').as_posix()}"
    user = quote_plus(str(pg.get("user") or "donna"))
    password = quote_plus(str(pg.get("password") or ""))
    database = str(pg.get("database") or "donna")
    port = int(pg.get("port") or 5432)
    sslmode = str(pg.get("sslmode") or "disable")
    auth = f"{user}:{password}@" if password or user else ""
    url = f"postgresql+psycopg://{auth}{host}:{port}/{database}"
    if sslmode and sslmode != "disable":
        url += f"?sslmode={sslmode}"
    return url


def redis_url(config: dict[str, Any] | None = None) -> str:
    """In-cluster Redis DSN. Same shape as postgres_url: optional dsn, else host/port/db.

    Empty host means Redis is not configured. Never default to a public Redis host.
    """
    config = config or cfg()
    rd = config.get("redis") or {}
    dsn = str(rd.get("dsn") or rd.get("url") or "").strip()
    if dsn:
        return dsn
    host = str(rd.get("host") or "").strip()
    if not host:
        return ""
    user = str(rd.get("user") or "").strip()
    password = str(rd.get("password") or "")
    port = int(rd.get("port") or 6379)
    db = int(rd.get("db") or 0)
    if user and password:
        auth = f"{quote_plus(user)}:{quote_plus(password)}@"
    elif password:
        auth = f":{quote_plus(password)}@"
    elif user:
        auth = f"{quote_plus(user)}@"
    else:
        auth = ""
    return f"redis://{auth}{host}:{port}/{db}"


def s3_endpoint(config: dict[str, Any] | None = None) -> str:
    config = config or cfg()
    s3 = config.get("s3") or {}
    explicit = str(s3.get("endpoint") or "").strip()
    if explicit:
        return explicit
    host = str(s3.get("host") or "").strip()
    port = s3.get("port")
    if not host or not port:
        return ""
    scheme = "https" if s3.get("secure") else "http"
    return f"{scheme}://{host}:{port}"


def vector_url(config: dict[str, Any] | None = None) -> str:
    config = config or cfg()
    vec = config.get("vector") or {}
    explicit = str(vec.get("endpoint") or "").strip()
    if explicit:
        return explicit
    host = str(vec.get("host") or "").strip()
    port = vec.get("port")
    if not host or not port:
        return ""
    return f"http://{host}:{port}"
