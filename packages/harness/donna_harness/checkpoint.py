"""LangGraph checkpointer factory. Postgres when DSN is available; memory otherwise.

PostgresSaver owns its tables via setup() — no Alembic migration required for phase 1.
"""

from __future__ import annotations

from typing import Any

# MIT: langgraph / langgraph-checkpoint-postgres


def to_psycopg_dsn(sqlalchemy_url: str) -> str:
    """Convert SQLAlchemy postgresql+psycopg:// URLs to psycopg DSN form."""
    url = (sqlalchemy_url or "").strip()
    if not url:
        return ""
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    if url.startswith("postgresql+psycopg2://"):
        return "postgresql://" + url[len("postgresql+psycopg2://") :]
    return url


def memory_checkpointer() -> Any:
    from langgraph.checkpoint.memory import InMemorySaver

    return InMemorySaver()


def postgres_checkpointer(dsn: str) -> Any:
    """Return a live PostgresSaver context-manager result after setup().

    Caller should keep the underlying connection open for the process lifetime.
    For short runs prefer ``with PostgresSaver.from_conn_string(dsn) as cp``.
    """
    from langgraph.checkpoint.postgres import PostgresSaver

    pg = to_psycopg_dsn(dsn)
    if not pg or pg.startswith("sqlite"):
        return memory_checkpointer()
    # from_conn_string yields a context manager; open and setup once.
    cm = PostgresSaver.from_conn_string(pg)
    saver = cm.__enter__()
    saver.setup()
    # Attach closer so callers can release if needed.
    saver._donna_cm = cm  # type: ignore[attr-defined]
    return saver


def get_checkpointer(dsn: str = "") -> Any:
    """Prefer Postgres when a non-sqlite DSN is provided; else in-memory."""
    raw = (dsn or "").strip()
    if not raw or raw.startswith("sqlite"):
        return memory_checkpointer()
    try:
        return postgres_checkpointer(raw)
    except Exception:
        # Fail soft to memory so unit/local sqlite still runs; durable mode needs Postgres.
        return memory_checkpointer()
