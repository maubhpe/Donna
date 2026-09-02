"""Worker: ARQ on in-cluster Redis, with DB-poll fallback if arq is missing."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from datetime import datetime, timezone

from donna_shared.config import ConfigError, load_config
from donna_shared.egress import EgressDenied, assert_allowed

log = logging.getLogger("donna.worker")
_STOP = False


def _handle_stop(signum, _frame) -> None:
    global _STOP
    _STOP = True
    log.info("worker stopping signal=%s", signum)


def _setup_logging(cfg: dict) -> None:
    level_name = str((cfg.get("app") or {}).get("log_level") or "info").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _redis_heartbeat(cfg: dict) -> str:
    from donna_api.runtime import redis_url

    url = redis_url(cfg)
    if not url:
        return "skipped"
    try:
        assert_allowed(url, cfg)
    except EgressDenied:
        return "denied"
    try:
        import redis
        from urllib.parse import unquote, urlparse
    except ImportError:
        return "skipped"
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if not host:
        return "skipped"
    password = unquote(parsed.password) if parsed.password else None
    db = 0
    path = (parsed.path or "").lstrip("/")
    if path:
        try:
            db = int(path.split("/")[0])
        except ValueError:
            db = 0
    try:
        client = redis.Redis(
            host=host,
            port=int(parsed.port or 6379),
            db=db,
            password=password,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        stamp = datetime.now(timezone.utc).isoformat()
        client.set("donna:worker:heartbeat", stamp, ex=60)
        client.ping()
        return "ok"
    except Exception:
        return "unavailable"


def _drain_runs(cfg: dict) -> str:
    try:
        from donna_api.db import ensure_ready, session_factory
        from donna_api.jobs import drain_queued_runs
    except ImportError:
        return "no-api"
    try:
        ensure_ready()
        db = session_factory()()
    except Exception:
        return "db-unavailable"
    try:
        n = drain_queued_runs(db, cfg)
    except Exception as exc:
        log.info("drain failed: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass
        return "error"
    finally:
        db.close()
    return f"ran:{n}"


def _run_arq(cfg: dict) -> bool:
    try:
        import arq  # noqa: F401
        from arq.worker import run_worker

        from donna_api.arq_worker import WorkerSettings, apply_redis_settings
        from donna_api.runtime import redis_url
    except ImportError:
        log.info("arq not installed; using DB poll fallback")
        return False
    url = redis_url(cfg)
    if not url:
        log.info("redis is not configured; using DB poll fallback")
        return False
    try:
        assert_allowed(url, cfg)
    except EgressDenied as exc:
        log.error("redis destination denied by egress allowlist: %s", exc)
        return False
    apply_redis_settings(cfg)
    log.info("donna-worker starting arq")
    run_worker(WorkerSettings)
    return True


def _poll_loop(cfg: dict) -> None:
    interval = int(os.environ.get("DONNA_WORKER_HEARTBEAT_S") or "15")
    log.info("donna-worker started (db poll fallback)")
    beats = 0
    while not _STOP:
        beats += 1
        redis_status = _redis_heartbeat(cfg)
        drain = _drain_runs(cfg)
        log.info("heartbeat n=%s redis=%s drain=%s", beats, redis_status, drain)
        for _ in range(interval):
            if _STOP:
                break
            time.sleep(1)
    log.info("donna-worker stopped after n=%s", beats)


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    try:
        cfg = load_config()
    except ConfigError as exc:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
        log.error("worker failed to load config: %s", exc)
        sys.exit(1)
    _setup_logging(cfg)
    if _run_arq(cfg):
        return
    _poll_loop(cfg)


if __name__ == "__main__":
    main()
