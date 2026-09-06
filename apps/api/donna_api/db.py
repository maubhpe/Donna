from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from donna_api.models import Base
from donna_api.runtime import postgres_url

# Register extra tables on Base.metadata before create_all.
from donna_api import memory_model as _memory_model  # noqa: F401

_engine: Engine | None = None
_Session: sessionmaker[Session] | None = None


def get_engine(config: dict | None = None) -> Engine:
    global _engine, _Session
    if _engine is not None:
        return _engine
    from donna_api.runtime import cfg

    dsn = postgres_url(config or cfg())
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if dsn.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    _engine = create_engine(dsn, **kwargs)
    if dsn.startswith("sqlite"):

        @event.listens_for(_engine, "connect")
        def _fk(dbapi_conn, _):  # type: ignore[no-untyped-def]
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    _Session = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)
    return _engine


def _alembic_upgrade() -> bool:
    try:
        from alembic import command
        from alembic.config import Config as AlembicConfig
    except ImportError:
        return False
    api_root = Path(__file__).resolve().parents[1]
    ini = api_root / "alembic.ini"
    if not ini.exists():
        return False
    ac = AlembicConfig(str(ini))
    ac.set_main_option("script_location", str(api_root / "alembic"))
    command.upgrade(ac, "head")
    return True


def init_db(config: dict | None = None) -> None:
    engine = get_engine(config)
    if not _alembic_upgrade():
        Base.metadata.create_all(engine)
        from donna_api.migrate import migrate

        migrate(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            try:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            except Exception:
                pass
            try:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception:
                pass


def session_factory() -> sessionmaker[Session]:
    if _Session is None:
        init_db()
    assert _Session is not None
    return _Session


_ready = False


def ensure_ready() -> None:
    global _ready
    if _ready:
        return
    from donna_api.runtime import cfg
    from donna_api.seed import seed_all

    config = cfg()
    init_db(config)
    db = session_factory()()
    try:
        seed_all(db, config)
    finally:
        db.close()
    _ready = True


def get_db() -> Generator[Session, None, None]:
    ensure_ready()
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()


def reset_engine() -> None:
    global _engine, _Session, _ready
    _ready = False
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _Session = None
