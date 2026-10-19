"""Donna API. Web clients talk only to this process."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from donna_shared.version import __version__
from donna_shared.config import ConfigError, load_config
from donna_shared.egress import EgressDenied, assert_allowed
from donna_shared.inference import InferenceNotConfigured

APP_NAME = "donna-api"
log = logging.getLogger("donna.api")


def _boot_db() -> None:
    """Seed Postgres/sqlite when reachable. /health must still work if DB is down."""
    import socket

    try:
        from donna_api.db import init_db, reset_engine, session_factory
        from donna_api.runtime import postgres_url
        from donna_api.seed import seed_all
    except ImportError as exc:
        log.warning("ORM unavailable (%s); serving health without database", exc)
        return

    cfg = load_config()
    dsn = postgres_url(cfg)
    if not dsn.startswith("sqlite"):
        pg = cfg.get("postgres") or {}
        host = str(pg.get("host") or "")
        port = int(pg.get("port") or 5432)
        try:
            socket.getaddrinfo(host, port)
        except OSError:
            log.warning("postgres host unresolvable; skip db boot")
            return
    try:
        init_db(cfg)
        db = session_factory()()
        try:
            seed_all(db, cfg)
        finally:
            db.close()
    except Exception as exc:
        log.warning("database not ready at boot (%s); serving health without seed", exc)
        if not dsn.startswith("sqlite"):
            reset_engine()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        _boot_db()
    except Exception as exc:
        log.warning("boot skipped: %s", exc)
    yield


def _mount_v1(app: FastAPI) -> None:
    import importlib
    names = (
        "auth",
        "users",
        "matters",
        "files",
        "chat",
        "assistant",
        "agents",
        "skills",
        "review",
        "outputs",
        "workflows",
        "tasks",
        "admin",
        "connectors",
        "runs",
        "playbooks",
        "libraries",
        "memory",
    )
    failed = []
    for name in names:
        try:
            mod = importlib.import_module("donna_api.routers." + name)
            app.include_router(mod.router, prefix="/v1")
        except Exception as exc:
            failed.append(name + ": " + str(exc))
            log.error("v1 router failed to mount %s: %s", name, exc)
    if failed:
        log.error("v1 CRUD incomplete: %s", "; ".join(failed))


def create_app() -> FastAPI:
    app = FastAPI(title="Donna API", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)

    try:
        cfg = load_config()
        app_cfg = cfg.get("app") or {}
        origins: list[str] = []
        public_url = str(app_cfg.get("public_url") or "").strip()
        if public_url:
            origins.append(public_url.rstrip("/"))
        bind = str(app_cfg.get("bind") or "").strip()
        web_port = app_cfg.get("web_port")
        if bind and web_port:
            origins.append(f"http://{bind}:{web_port}")
        if origins:
            app.add_middleware(
                CORSMiddleware,
                allow_origins=origins,
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            )
    except ConfigError:
        pass

    @app.exception_handler(EgressDenied)
    async def _egress(_req: Request, exc: EgressDenied) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(InferenceNotConfigured)
    async def _noprov(_req: Request, exc: InferenceNotConfigured) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.get("/health")
    def health() -> JSONResponse:
        try:
            cfg = load_config()
        except ConfigError:
            return JSONResponse(
                status_code=503,
                content={"status": "unhealthy", "service": APP_NAME, "error": "config"},
            )
        app_cfg = cfg.get("app") or {}
        egress = cfg.get("egress") or {}
        return JSONResponse(
            {
                "status": "ok",
                "service": APP_NAME,
                "app": app_cfg.get("name") or "Donna",
                "network_mode": egress.get("network_mode"),
                "allow_public_endpoints": bool(egress.get("allow_public_endpoints")),
                "inference_configured": bool(str((cfg.get("inference") or {}).get("base_url") or "").strip()),
            }
        )

    @app.get("/ready")
    def ready() -> JSONResponse:
        try:
            cfg = load_config()
        except ConfigError:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "service": APP_NAME, "error": "config"},
            )
        egress = cfg.get("egress") or {}
        if not isinstance(egress.get("allowlist"), list):
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "service": APP_NAME, "error": "egress"},
            )
        return JSONResponse({"status": "ready", "service": APP_NAME})

    @app.post("/v1/internal/egress-check")
    def egress_check(payload: dict[str, Any]) -> dict[str, Any]:
        """Operator/test helper. Does not perform the outbound call."""
        destination = str((payload or {}).get("url") or "")
        try:
            cfg = load_config()
            host = assert_allowed(destination, cfg)
        except ConfigError as exc:
            raise HTTPException(status_code=503, detail="config") from exc
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail="egress_denied") from exc
        return {"allowed": True, "host": host}

    @app.get("/v1/internal/inference-status")
    def inference_status() -> dict[str, Any]:
        cfg = load_config()
        inference = cfg.get("inference") or {}
        return {
            "base_url_set": bool(str(inference.get("base_url") or "").strip()),
            "telemetry": bool(inference.get("telemetry")),
            "chat_model": inference.get("chat_model") or "",
        }

    _mount_v1(app)
    try:
        from donna_api.routers import office
        app.include_router(office.router)
        app.include_router(office.v1_router)
    except Exception as exc:
        log.error("office router failed to mount: %s", exc)
    return app


app = create_app()
