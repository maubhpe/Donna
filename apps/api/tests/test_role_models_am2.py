"""AM2/AM4: role → model enables (none default, assistant multi, worker/embed single).

AM4: configured providers are always role-enabled; only model toggles gate pickers.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.models import Agent, Base, Org, Provider, ProviderModel, RoleModelEnable  # noqa: E402
from donna_api.role_models import (  # noqa: E402
    ModelsError,
    apply_patch,
    is_model_on,
    is_provider_on,
    list_assistant_picker,
    list_models_admin,
)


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


def _agents(db: Session) -> tuple[Agent, Agent]:
    cos = Agent(id="cos-1", org_id="org-1", name="Legal Assistant", kind="legal_assistant", worker_type="legal_assistant")
    worker = Agent(id="w-1", org_id="org-1", name="Specialist Worker", kind="worker", worker_type="specialist_worker")
    db.add_all([cos, worker])
    db.commit()
    return cos, worker


def test_none_enabled_by_default(db: Session) -> None:
    p = _provider(db)
    snap = list_models_admin(db, "org-1")
    assert len(snap["providers"]) == 1
    assert snap["providers"][0]["models"][0]["name"] == "llama3"
    # AM4: configured provider appears enabled for every role; no models on yet.
    assert snap["assignments"]["assistant"]["providers"] == {p.id: True}
    assert snap["assignments"]["assistant"]["models"] == []
    assert list_assistant_picker(db, "org-1") == []
    assert is_provider_on(db, "org-1", "assistant", p.id)


def test_assistant_multi_and_all_none_scoped_to_provider(db: Session) -> None:
    a = _provider(db, "p-a", "Alpha", ["one", "two"])
    b = _provider(db, "p-b", "Beta", ["three"])
    apply_patch(db, "org-1", role="assistant", provider_id=a.id, set_all=True)
    db.commit()
    assert is_provider_on(db, "org-1", "assistant", a.id)
    assert is_model_on(db, "org-1", "assistant", a.id, "one")
    assert is_model_on(db, "org-1", "assistant", a.id, "two")
    assert not is_model_on(db, "org-1", "assistant", b.id, "three")
    labels = {m["label"] for m in list_assistant_picker(db, "org-1")}
    assert labels == {"Alpha - one", "Alpha - two"}

    apply_patch(db, "org-1", role="assistant", provider_id=b.id, model_name="three", model_enabled=True)
    db.commit()
    labels = {m["label"] for m in list_assistant_picker(db, "org-1")}
    assert "Beta - three" in labels

    apply_patch(db, "org-1", role="assistant", provider_id=a.id, set_none=True)
    db.commit()
    labels = {m["label"] for m in list_assistant_picker(db, "org-1")}
    assert labels == {"Beta - three"}


def test_legacy_provider_flag_ignored(db: Session) -> None:
    """AM4: stale model_name='' disabled rows must not hide enabled models."""
    p = _provider(db)
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, set_all=True)
    db.commit()
    assert len(list_assistant_picker(db, "org-1")) == 2
    db.add(
        RoleModelEnable(
            org_id="org-1",
            role="assistant",
            provider_id=p.id,
            model_name="",
            enabled=False,
        )
    )
    db.commit()
    assert len(list_assistant_picker(db, "org-1")) == 2
    # provider_enabled patch is accepted but does not gate models
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, provider_enabled=False)
    db.commit()
    assert len(list_assistant_picker(db, "org-1")) == 2
    assert is_model_on(db, "org-1", "assistant", p.id, "llama3")


def test_globally_disabled_provider_hidden(db: Session) -> None:
    p = _provider(db)
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, set_all=True)
    p.enabled = False
    db.commit()
    assert list_assistant_picker(db, "org-1") == []


def test_worker_single_select_across_providers(db: Session) -> None:
    a = _provider(db, "p-a", "A", ["wa", "wb"])
    b = _provider(db, "p-b", "B", ["wc"])
    _agents(db)
    apply_patch(db, "org-1", role="worker", provider_id=a.id, model_name="wa", model_enabled=True)
    apply_patch(db, "org-1", role="worker", provider_id=b.id, model_name="wc", model_enabled=True)
    db.commit()
    assert not is_model_on(db, "org-1", "worker", a.id, "wa")
    assert is_model_on(db, "org-1", "worker", b.id, "wc")
    worker = db.get(Agent, "w-1")
    assert worker is not None
    assert worker.provider_id == b.id
    assert worker.model_name == "wc"
    with pytest.raises(ModelsError, match="All/None"):
        apply_patch(db, "org-1", role="worker", provider_id=a.id, set_all=True)


def test_embedder_single_select_and_kind(db: Session) -> None:
    p = _provider(db, models=["chat-a", "nomic-embed-text"])
    apply_patch(db, "org-1", role="embedder", provider_id=p.id, model_name="nomic-embed-text", model_enabled=True)
    db.commit()
    kinds = {m.name: m.kind for m in p.models}
    assert kinds["nomic-embed-text"] == "embed"
    apply_patch(db, "org-1", role="embedder", provider_id=p.id, model_name="chat-a", model_enabled=True)
    db.commit()
    assert is_model_on(db, "org-1", "embedder", p.id, "chat-a")
    assert not is_model_on(db, "org-1", "embedder", p.id, "nomic-embed-text")


def test_assistant_syncs_chief_when_unbound(db: Session) -> None:
    p = _provider(db)
    cos, _ = _agents(db)
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, model_name="llama3", model_enabled=True)
    db.commit()
    db.refresh(cos)
    assert cos.provider_id == p.id
    assert cos.model_name == "llama3"
    apply_patch(db, "org-1", role="assistant", provider_id=p.id, model_name="llama3", model_enabled=False)
    db.commit()
    db.refresh(cos)
    assert not cos.model_name


def test_unknown_role_rejected(db: Session) -> None:
    p = _provider(db)
    with pytest.raises(ModelsError, match="role must"):
        apply_patch(db, "org-1", role="reviewer", provider_id=p.id, model_name="llama3", model_enabled=True)


def test_foreign_provider_rejected(db: Session) -> None:
    with pytest.raises(ModelsError, match="not found"):
        apply_patch(db, "org-1", role="assistant", provider_id="missing", model_name="x", model_enabled=True)
