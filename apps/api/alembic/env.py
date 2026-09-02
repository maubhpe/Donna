"""Alembic env. URL comes from Donna config, never a hardcoded host."""
from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import pool, create_engine

API_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = API_ROOT.parents[1]
for p in (
    API_ROOT,
    REPO_ROOT / "packages" / "shared-py",
    REPO_ROOT / "packages" / "harness",
    REPO_ROOT / "packages" / "skills",
):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from donna_api.models import Base  # noqa: E402
from donna_api.runtime import cfg, postgres_url  # noqa: E402

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = postgres_url(cfg())
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = postgres_url(cfg())
    connectable = create_engine(url, poolclass=pool.NullPool, future=True)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
