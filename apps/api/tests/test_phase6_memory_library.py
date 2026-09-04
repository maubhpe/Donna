"""Phase 6: Memory injection + Libraries RAG on Approve (no live GPU)."""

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

from donna_api.library_rag import index_library_item, library_fts_search  # noqa: E402
from donna_api.memory import (  # noqa: E402
    create_memory,
    format_memory_block,
    memory_system_suffix,
)
from donna_api.models import (  # noqa: E402
    Base,
    Chunk,
    File,
    LibraryChunk,
    LibraryItem,
    Matter,
    Org,
    User,
)
from donna_api.promote import (  # noqa: E402
    STATUS_APPROVED,
    approve_promote,
    propose_promote,
)
from donna_api.retrieve import hybrid_retrieve  # noqa: E402
from donna_api.retrieval.fts import index_chunk_text  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    owner = User(id="owner-1", org_id=org.id, email="o@example.com", display_name="Owner", password_hash="x")
    lawyer = User(id="lawyer-1", org_id=org.id, email="l@example.com", display_name="Lawyer", password_hash="x")
    matter = Matter(id="matter-1", org_id=org.id, title="M", owner_id=owner.id)
    session.add_all([org, owner, lawyer, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_user_memory_affects_system_suffix_without_repaste(db: Session) -> None:
    create_memory(
        db,
        org_id="org-1",
        scope="user",
        content="Never use shall in client emails.",
        actor_id="lawyer-1",
        title="Email tone",
        user_id="lawyer-1",
    )
    db.commit()
    block = memory_system_suffix(
        db, org_id="org-1", actor_id="lawyer-1", matter_id="matter-1"
    )
    assert "Standing instructions (Memory)" in block
    assert "Never use shall in client emails" in block
    assert "[user]" in block
    # Different user does not see it
    other = memory_system_suffix(
        db, org_id="org-1", actor_id="owner-1", matter_id="matter-1"
    )
    assert "Never use shall" not in other


def test_format_memory_block_scopes(db: Session) -> None:
    create_memory(
        db,
        org_id="org-1",
        scope="org",
        content="Cite AGLC4.",
        actor_id="owner-1",
        title="Citations",
    )
    create_memory(
        db,
        org_id="org-1",
        scope="matter",
        content="Defined term: Agreement means the NDA.",
        actor_id="lawyer-1",
        matter_id="matter-1",
    )
    db.commit()
    items_block = memory_system_suffix(
        db, org_id="org-1", actor_id="lawyer-1", matter_id="matter-1"
    )
    assert "Cite AGLC4" in items_block
    assert "Defined term" in items_block
    assert format_memory_block([]) == ""


def test_approve_indexes_library_chunks(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Indemnity precedent",
        collection_key="precedents",
        scrub_preview=(
            "The Indemnifying Party shall indemnify the Indemnified Party against "
            "all Losses arising from a breach of confidentiality obligations."
        ),
    )
    db.commit()
    prop = approve_promote(
        db,
        prop,
        matter=matter,
        actor_id="lawyer-1",
        actor_roles=["lawyer"],
        config={},
    )
    db.commit()
    assert prop.status == STATUS_APPROVED
    item = db.get(LibraryItem, prop.library_item_id)
    assert item is not None
    assert item.rag_indexed is True
    chunks = db.query(LibraryChunk).filter(LibraryChunk.library_item_id == item.id).all()
    assert len(chunks) >= 1
    assert any("indemnif" in (c.tsv or c.text or "").lower() for c in chunks)


def test_library_on_hits_promoted_precedent(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="UniqueZebraClause precedent",
        collection_key="precedents",
        scrub_preview="UniqueZebraClause requires notice within fourteen business days.",
    )
    db.commit()
    approve_promote(
        db,
        prop,
        matter=matter,
        actor_id="lawyer-1",
        actor_roles=["lawyer"],
        config={},
    )
    db.commit()

    # Matter vault has unrelated text only
    f = File(
        id="file-1",
        org_id="org-1",
        matter_id="matter-1",
        filename="notes.txt",
        mime="text/plain",
        byte_size=20,
        content_hash="abc",
        object_key="x",
        created_by="lawyer-1",
    )
    db.add(f)
    db.flush()
    ch = Chunk(
        id="chunk-1",
        matter_id="matter-1",
        file_id=f.id,
        ordinal=0,
        locator="c.1",
        text="Ordinary matter notes about fees.",
        tsv=index_chunk_text("Ordinary matter notes about fees."),
    )
    db.add(ch)
    db.commit()

    off = hybrid_retrieve(
        db, {}, "matter-1", "UniqueZebraClause fourteen", k=8, library_on=False, org_id="org-1"
    )
    assert all(h.get("source") != "library" for h in off)
    assert not any("UniqueZebraClause" in (h.get("snippet") or h.get("quote") or "") for h in off)

    on = hybrid_retrieve(
        db, {}, "matter-1", "UniqueZebraClause fourteen", k=8, library_on=True, org_id="org-1"
    )
    assert any(h.get("source") == "library" for h in on)
    assert any("UniqueZebraClause" in (h.get("snippet") or h.get("quote") or "") for h in on)

    # Direct FTS also finds it
    hits = library_fts_search(db, "org-1", "UniqueZebraClause", limit=5)
    assert hits
    assert hits[0]["source"] == "library"


def test_reindex_idempotent(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Form",
        collection_key="forms",
        scrub_preview="Engagement letter boilerplate paragraph one.",
    )
    db.commit()
    prop = approve_promote(
        db, prop, matter=matter, actor_id="lawyer-1", actor_roles=["lawyer"], config={}
    )
    db.commit()
    item = db.get(LibraryItem, prop.library_item_id)
    assert item is not None
    n1 = len(index_library_item(db, item, config={}))
    n2 = len(index_library_item(db, item, config={}))
    assert n1 == n2
    assert db.query(LibraryChunk).filter(LibraryChunk.library_item_id == item.id).count() == n1
