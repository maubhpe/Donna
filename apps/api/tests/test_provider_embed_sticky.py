"""B2: Embed model sticky — discover/modify persist ProviderModel kind=embed."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.models import Base, Org, Provider, ProviderModel  # noqa: E402
from donna_api.role_models import apply_embed_choice  # noqa: E402
from donna_api.routers.admin import (  # noqa: E402
    replace_provider_models,
    _prior_embed_names,
)


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    session.add(org)
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _provider(db: Session) -> Provider:
    p = Provider(
        id="prov-1",
        org_id="org-1",
        name="Local",
        kind="openai_compatible",
        base_url="http://localhost:11434/v1",
        enabled=True,
    )
    db.add(p)
    db.commit()
    return p


def test_replace_marks_chosen_embed(db: Session) -> None:
    p = _provider(db)
    replace_provider_models(
        db,
        p.id,
        ["gpt-oss:20b", "nomic-embed-text", "llama3"],
        embed_model="nomic-embed-text",
    )
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert rows["nomic-embed-text"] == "embed"
    assert rows["gpt-oss:20b"] == "chat"
    assert rows["llama3"] == "chat"


def test_replace_preserves_prior_embed_when_no_override(db: Session) -> None:
    p = _provider(db)
    replace_provider_models(db, p.id, ["a", "b", "c"], embed_model="b")
    db.commit()
    prior = _prior_embed_names(db, p.id)
    assert prior == {"b"}
    # Rediscover without embed_model — must not wipe embed kind for b
    replace_provider_models(db, p.id, ["a", "b", "c", "d"], preserve_embeds=prior)
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert rows["b"] == "embed"
    assert rows["a"] == "chat"
    assert rows["d"] == "chat"


def test_replace_override_beats_preserve(db: Session) -> None:
    p = _provider(db)
    replace_provider_models(db, p.id, ["a", "b"], embed_model="a")
    db.commit()
    prior = _prior_embed_names(db, p.id)
    replace_provider_models(db, p.id, ["a", "b"], embed_model="b", preserve_embeds=prior)
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert rows["b"] == "embed"
    assert rows["a"] == "chat"


def test_apply_embed_choice_demotes_previous(db: Session) -> None:
    p = _provider(db)
    replace_provider_models(db, p.id, ["a", "b", "c"], embed_model="a")
    db.commit()
    apply_embed_choice(db, p.id, "c")
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert rows["c"] == "embed"
    assert rows["a"] == "chat"
    assert rows["b"] == "chat"


def test_apply_embed_choice_noop_when_empty(db: Session) -> None:
    p = _provider(db)
    apply_embed_choice(db, p.id, "")
    db.commit()
    assert db.query(ProviderModel).filter(ProviderModel.provider_id == p.id).count() == 0


def test_apply_embed_choice_inserts_when_no_models(db: Session) -> None:
    p = _provider(db)
    apply_embed_choice(db, p.id, "nomic-embed-text")
    db.commit()
    rows = list(db.query(ProviderModel).filter(ProviderModel.provider_id == p.id))
    assert len(rows) == 1
    assert rows[0].name == "nomic-embed-text"
    assert rows[0].kind == "embed"


def test_replace_inserts_missing_embed_omitted_by_discover(db: Session) -> None:
    p = _provider(db)
    replace_provider_models(
        db,
        p.id,
        ["gpt-oss:20b", "llama3"],
        embed_model="nomic-embed-text",
    )
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert rows["nomic-embed-text"] == "embed"
    assert rows["gpt-oss:20b"] == "chat"
    assert rows["llama3"] == "chat"


def test_replace_without_embed_registers_all_chat(db: Session) -> None:
    """AM1: add/discover with no chat/embed pick persists every name for later assign."""
    p = _provider(db)
    replace_provider_models(db, p.id, ["gpt-oss:20b", "nomic-embed-text", "llama3"])
    db.commit()
    rows = {m.name: m.kind for m in db.query(ProviderModel).filter(ProviderModel.provider_id == p.id)}
    assert set(rows) == {"gpt-oss:20b", "nomic-embed-text", "llama3"}
    assert all(kind == "chat" for kind in rows.values())
