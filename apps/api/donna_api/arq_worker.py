"""ARQ worker settings. Redis URL from Donna config. No second Redis. No public Redis.

Compose / `python -m donna_worker` start this when `arq` is importable:

    python -m arq donna_api.arq_worker.WorkerSettings
    python -m donna_worker

Job functions import the same egress-gated clients the API uses. They do not
open their own sockets. Redis itself is allowlist-gated via assert_allowed.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import unquote, urlparse

log = logging.getLogger("donna.arq")


def redis_settings_from_config(config: dict[str, Any] | None = None):
    """Build ARQ RedisSettings from Donna config. Fail closed if Redis is unset."""
    from arq.connections import RedisSettings

    from donna_api.runtime import cfg, redis_url
    from donna_shared.egress import assert_allowed

    config = config or cfg()
    url = redis_url(config)
    if not url:
        raise RuntimeError("redis is not configured")
    assert_allowed(url, config)
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if not host:
        raise RuntimeError("redis url has no host")
    # Compose redis is appendonly only this phase (no requirepass). AUTH with a
    # seeded config password crashes ARQ. Keep password off until a named
    # redis recreate adds --requirepass.
    password = None
    database = 0
    path = (parsed.path or "").lstrip("/")
    if path:
        try:
            database = int(path.split("/")[0])
        except ValueError:
            database = 0
    return RedisSettings(
        host=host,
        port=int(parsed.port or 6379),
        database=database,
        password=password,
    )


def apply_redis_settings(config: dict[str, Any] | None = None) -> None:
    """ARQ reads WorkerSettings.redis_settings from the class dict, not a descriptor."""
    WorkerSettings.redis_settings = redis_settings_from_config(config)


async def startup(ctx: dict) -> None:
    from donna_api.db import ensure_ready
    from donna_api.runtime import cfg, redis_url
    from donna_shared.egress import assert_allowed

    config = cfg()
    url = redis_url(config)
    if not url:
        raise RuntimeError("redis is not configured")
    assert_allowed(url, config)
    await asyncio.to_thread(ensure_ready)
    ctx["config"] = config
    log.info("arq worker ready")


async def shutdown(ctx: dict) -> None:
    log.info("arq worker stopping")


async def process_agent_run(ctx: dict, run_id: str) -> dict:
    from donna_api.jobs import process_agent_run as sync_run

    return await asyncio.to_thread(sync_run, run_id, ctx.get("config"))


async def process_agent_task(ctx: dict, task_id: str) -> dict:
    from donna_api.jobs import process_agent_task as sync_task

    return await asyncio.to_thread(sync_task, task_id, ctx.get("config"))



async def process_assistant_run(ctx: dict, run_id: str) -> dict:
    from donna_api.jobs import process_assistant_run as sync_asst

    return await asyncio.to_thread(sync_asst, run_id, ctx.get("config"))

async def process_workflow_run(ctx: dict, run_id: str) -> dict:
    from donna_api.jobs import process_workflow_run as sync_wf

    return await asyncio.to_thread(sync_wf, run_id, ctx.get("config"))


async def drain_queued(ctx: dict) -> int:
    """Safety net for DB-queued rows that were not enqueued (arq missing at submit time)."""

    def _drain() -> int:
        from donna_api.db import session_factory
        from donna_api.jobs import drain_queued_runs

        db = session_factory()()
        try:
            return drain_queued_runs(db, ctx.get("config"))
        finally:
            db.close()

    return await asyncio.to_thread(_drain)


def _cron_jobs():
    try:
        from arq import cron
    except ImportError:
        return []
    return [cron(drain_queued, second={0, 15, 30, 45})]


class WorkerSettings:
    functions = [process_agent_run, process_agent_task, process_assistant_run, process_workflow_run, drain_queued]
    cron_jobs = _cron_jobs()
    redis_settings = None
    on_startup = startup
    on_shutdown = shutdown
    job_timeout = 600
    max_tries = 1
    keep_result = 3600
    max_jobs = 10

try:
    apply_redis_settings()
except Exception:
    pass
