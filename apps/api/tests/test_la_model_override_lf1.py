"""LF1: Legal Assistant per-turn model override from robot picker."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.models import Base, Org, Provider, ProviderModel, RoleModelEnable  # noqa: E402
from donna_api.role_models import (  # noqa: E402
    ModelsError,
    apply_patch,
    list_assistant_picker,
    parse_assistant_picker_id,
    picker_id_for,
    resolve_assistant_chat_model,
)
from donna_api.routers.chat import ChatIn  # noqa: E402
from donna_api.llm import provider_pair  # noqa: E402
from donna_api.models import Agent  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    session.add(Org(id="org-1", name="Test"))
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _provider(db: Session, pid: str = "prov-1", name: str = "Local", models: list[str] | None = None) -> Provider:
    p = Provider(
        id=pid,
        org_id="org-1",
        name=name,
        kind="openai_compatible",
        base_url="http://localhost:11434/v1",
        enabled=True,
    )
    db.add(p)
    db.flush()
    for n in models or ["llama3", "mistral"]:
        db.add(ProviderModel(provider_id=p.id, name=n, kind="chat"))
    db.commit()
    return p


def test_parse_assistant_picker_id() -> None:
    assert parse_assistant_picker_id("prov-1::llama3") == ("prov-1", "llama3")
    assert parse_assistant_picker_id("llama3") == ("", "llama3")
    assert parse_assistant_picker_id("") == ("", "")
    assert parse_assistant_picker_id("unconfigured") == ("", "")


def test_picker_id_for() -> None:
    assert picker_id_for("prov-1", "llama3") == "prov-1::llama3"
    assert picker_id_for("", "llama3") == "llama3"
    assert picker_id_for(None, None) == "unconfigured"


def test_chat_in_accepts_model_name() -> None:
    body = ChatIn(text="hi", model_name="prov-1::llama3")
    assert body.model_name == "prov-1::llama3"
    assert ChatIn(text="hi").model_name == ""


def test_resolve_override_requires_admin_enabled(db: Session) -> None:
    p = _provider(db)
    assert resolve_assistant_chat_model(db, "org-1", "") is None
    with pytest.raises(ModelsError, match="no Admin-enabled"):
        resolve_assistant_chat_model(db, "org-1", f"{p.id}::llama3")

    apply_patch(db, "org-1", role="assistant", provider_id=p.id, model_name="llama3", model_enabled=True)
    db.commit()
    hit = resolve_assistant_chat_model(db, "org-1", f"{p.id}::llama3")
    assert hit is not None
    assert hit["provider_id"] == p.id
    assert hit["model_name"] == "llama3"
    assert hit["picker_id"] == f"{p.id}::llama3"

    # Disabled / unknown model must not be silently ignored
    with pytest.raises(ModelsError, match="not an Admin-enabled"):
        resolve_assistant_chat_model(db, "org-1", f"{p.id}::mistral")


def test_resolve_bare_model_name_when_unique(db: Session) -> None:
    p = _provider(db)
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, model_name="llama3", model_enabled=True)
    db.commit()
    hit = resolve_assistant_chat_model(db, "org-1", "llama3")
    assert hit is not None
    assert hit["picker_id"] == f"{p.id}::llama3"


def test_provider_pair_honors_override(db: Session) -> None:
    p = _provider(db)
    other = _provider(db, pid="prov-2", name="Other", models=["gpt-oss"])
    apply_patch(db, "org-1", role="assistant", provider_id=other.id, model_name="gpt-oss", model_enabled=True)
    db.commit()
    agent = Agent(
        id="cos-1",
        org_id="org-1",
        name="Legal Assistant",
        kind="legal_assistant",
        worker_type="legal_assistant",
        provider_id=p.id,
        model_name="llama3",
    )
    db.add(agent)
    db.commit()
    cfg = {"inference": {"base_url": "", "api_key": ""}}
    base, key, model, *_ = provider_pair(
        db, cfg, agent, model_override="gpt-oss", provider_id_override=other.id
    )
    assert model == "gpt-oss"
    assert base == other.base_url
    # Agent binding unchanged
    db.refresh(agent)
    assert agent.model_name == "llama3"
    assert agent.provider_id == p.id


def test_list_assistant_picker_id_format(db: Session) -> None:
    p = _provider(db)
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, set_all=True)
    db.commit()
    rows = list_assistant_picker(db, "org-1")
    assert rows
    assert all("::" in r["id"] for r in rows)
