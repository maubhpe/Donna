"""L4: Assistant Library opt-in — Library retrieval only when library_retrieval is on."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.memory import library_retrievable  # noqa: E402
from donna_api.models import (  # noqa: E402
    Base,
    Chunk,
    File,
    LibraryCollection,
    LibraryItem,
    Matter,
    Org,
    User,
)
from donna_api.promote import ensure_default_collections  # noqa: E402
from donna_api.retrieve import hybrid_retrieve, library_retrieve  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402
from donna_api.routers.chat import ChatIn  # noqa: E402

CFG = {"inference": {"base_url": "", "embed_model": "", "api_key": ""}, "vector": {"url": ""}}


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    lawyer = User(id="lawyer-1", org_id=org.id, email="l@example.com", display_name="Lawyer", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="Acme v Beta", owner_id=lawyer.id)
    session.add_all([org, lawyer, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _seed_matter_and_library(db: Session) -> LibraryItem:
    f = File(
        id="file-1",
        org_id="org-1",
        matter_id="matter-1",
        filename="contract.txt",
        mime="text/plain",
        byte_size=40,
        content_hash="abc",
        object_key="matter-1/contract.txt",
        created_by="lawyer-1",
    )
    db.add(f)
    db.flush()
    db.add(
        Chunk(
            id="chunk-1",
            matter_id="matter-1",
            file_id=f.id,
            ordinal=0,
            locator="p1",
            text="The matter indemnity clause requires notice within thirty days.",
            tsv="the matter indemnity clause requires notice within thirty days",
        )
    )
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "precedents")
    item = LibraryItem(
        id="lib-1",
        org_id="org-1",
        collection_id=coll.id,
        title="Firm indemnity precedent",
        summary="standard indemnity wording",
        body_text="Firm library indemnity precedent: notice within fourteen days is preferred.",
        source_kind="knowledge",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        rag_indexed=False,
    )
    db.add(item)
    db.commit()
    return item


def test_library_retrievable_requires_toggle_and_approval(db: Session) -> None:
    item = _seed_matter_and_library(db)
    assert library_retrievable(item, library_on=False) is False
    assert library_retrievable(item, library_on=True) is True
    item.approved_by = ""
    assert library_retrievable(item, library_on=True) is False


def test_library_retrieve_noop_when_off(db: Session) -> None:
    _seed_matter_and_library(db)
    assert library_retrieve(db, "org-1", "indemnity", library_on=False, k=8) == []


def test_library_retrieve_returns_shelf_when_on(db: Session) -> None:
    _seed_matter_and_library(db)
    hits = library_retrieve(db, "org-1", "indemnity notice", library_on=True, k=8)
    assert hits
    assert all(h.get("source") == "library" for h in hits)
    assert hits[0].get("library_item_id") == "lib-1"


def test_hybrid_retrieve_matter_only_when_library_off(db: Session) -> None:
    _seed_matter_and_library(db)
    hits = hybrid_retrieve(
        db,
        CFG,
        "matter-1",
        "indemnity notice",
        8,
        org_id="org-1",
        library_retrieval=False,
    )
    assert hits
    assert all(h.get("source") != "library" for h in hits)
    assert any(h.get("file_id") == "file-1" for h in hits)


def test_hybrid_retrieve_includes_library_when_on(db: Session) -> None:
    _seed_matter_and_library(db)
    hits = hybrid_retrieve(
        db,
        CFG,
        "matter-1",
        "indemnity notice",
        8,
        org_id="org-1",
        library_retrieval=True,
    )
    sources = {h.get("source") for h in hits}
    assert "library" in sources
    assert any(h.get("file_id") == "file-1" for h in hits) or any(
        (h.get("snippet") or "").lower().find("matter") >= 0 for h in hits
    )


def test_sandbox_vault_search_respects_flag(db: Session) -> None:
    _seed_matter_and_library(db)
    off = Sandbox(db, CFG, "matter-1", "lawyer-1", org_id="org-1", library_retrieval=False)
    off_hits = off.vault_search(query="indemnity", k=8).data["hits"]
    assert all(h.get("source") != "library" for h in off_hits)

    on = Sandbox(db, CFG, "matter-1", "lawyer-1", org_id="org-1", library_retrieval=True)
    on_result = on.vault_search(query="indemnity", k=8)
    assert on_result.data["library_retrieval"] is True
    assert any(h.get("source") == "library" for h in on_result.data["hits"])


def test_chat_in_wants_library_aliases() -> None:
    assert ChatIn(text="hi").wants_library() is False
    assert ChatIn(text="hi", library_retrieval=True).wants_library() is True
    assert ChatIn(text="hi", use_libraries=True).wants_library() is True


def test_library_retrieve_scopes_to_library_key(db: Session) -> None:
    """F4/F3: selecting a Library collection (library_key) scopes shelf hits to that shelf."""
    _seed_matter_and_library(db)
    cols = ensure_default_collections(db, "org-1")
    forms = next(c for c in cols if c.key == "forms")
    db.add(
        LibraryItem(
            id="lib-forms-1",
            org_id="org-1",
            collection_id=forms.id,
            title="Indemnity form",
            summary="forms indemnity",
            body_text="Forms library indemnity notice fourteen days preferred.",
            source_kind="knowledge",
            created_by="lawyer-1",
            approved_by="lawyer-1",
            rag_indexed=False,
        )
    )
    db.commit()
    all_hits = library_retrieve(db, "org-1", "indemnity", library_on=True, k=8)
    assert {h.get("library_item_id") for h in all_hits} >= {"lib-1", "lib-forms-1"}
    forms_hits = library_retrieve(
        db, "org-1", "indemnity", library_on=True, k=8, library_key="forms"
    )
    assert forms_hits
    assert all(h.get("library_item_id") == "lib-forms-1" for h in forms_hits)
    prec_hits = library_retrieve(
        db, "org-1", "indemnity", library_on=True, k=8, library_key="precedents"
    )
    assert prec_hits
    assert all(h.get("library_item_id") == "lib-1" for h in prec_hits)
    missing = library_retrieve(
        db, "org-1", "indemnity", library_on=True, k=8, library_key="no-such-shelf"
    )
    assert missing == []
