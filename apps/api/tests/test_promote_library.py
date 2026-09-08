"""cw-5 governed promote-to-library: human gate, library land, fail-closed (no network)."""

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

from donna_api.models import (  # noqa: E402
    Base,
    File,
    LibraryCollection,
    LibraryItem,
    Matter,
    Org,
    User,
)
from donna_api.promote import (  # noqa: E402
    STATUS_APPROVED,
    STATUS_PROPOSED,
    STATUS_REJECTED,
    PromoteError,
    approve_promote,
    can_approve_promote,
    ensure_default_collections,
    get_collection_by_key,
    item_out,
    list_library_items,
    proposal_out,
    propose_promote,
    reject_promote,
    scrub_text,
)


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


def test_scrub_redacts_secrets() -> None:
    raw = "Clause text api_key=sk-secret-123 and Bearer abc.def OK password: hunter2"
    cleaned = scrub_text(raw)
    assert "sk-secret" not in cleaned
    assert "hunter2" not in cleaned
    assert "[REDACTED]" in cleaned
    assert "Clause text" in cleaned


def test_propose_does_not_land_in_libraries(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="NDA playbook notes",
        collection_key="precedents",
        source_kind="knowledge",
        scrub_preview="Reusable indemnity clause. api_key=should-go",
    )
    db.commit()
    assert prop.status == STATUS_PROPOSED
    assert prop.library_item_id is None
    assert "should-go" not in prop.scrub_preview
    items = list_library_items(db, org_id="org-1")
    assert items == []
    out = proposal_out(prop, can_approve=False)
    assert out["in_libraries"] is False
    assert out["status"] == "proposed"
    blob = str(out).lower()
    for bad in ("password", "api_key", "secret", "token", "authorization"):
        # keys like source_file_id ok; secret values must not appear
        assert "should-go" not in blob
        assert "hunter" not in blob


def test_approve_lands_without_rag_index(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Firm form snippet",
        collection_key="forms",
        scrub_preview="Standard engagement letter paragraph.",
    )
    db.commit()
    # Lawyer with matter access can approve (no partner theatre)
    assert can_approve_promote(["lawyer"], "lawyer-1", matter) is True
    assert can_approve_promote(["reviewer"], "lawyer-1", matter) is False

    prop = approve_promote(
        db,
        prop,
        matter=matter,
        actor_id="lawyer-1",
        actor_roles=["lawyer"],
    )
    db.commit()
    assert prop.status == STATUS_APPROVED
    assert prop.library_item_id
    rows = list_library_items(db, org_id="org-1")
    assert len(rows) == 1
    item, coll = rows[0]
    assert coll.key == "forms"
    assert item.rag_indexed is False
    assert item.title == "Firm form snippet"
    # L2: firm copy only — no Matter FK/link or Matter file metadata
    assert item.source_matter_id is None
    assert item.source_file_id is None
    payload = item_out(item, coll)
    assert payload["rag_indexed"] is False
    assert payload["source_matter_id"] is None
    assert payload["source_file_id"] is None
    assert db.query(LibraryItem).filter(LibraryItem.rag_indexed.is_(True)).count() == 0


def test_app_admin_can_approve(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Leg note",
        collection_key="legislation",
        scrub_preview="Citation of local statute summary.",
    )
    db.commit()
    assert can_approve_promote(["app_admin"], "admin-x", matter) is True
    prop = approve_promote(
        db,
        prop,
        matter=matter,
        actor_id="admin-x",
        actor_roles=["app_admin"],
    )
    db.commit()
    assert prop.status == STATUS_APPROVED


def test_reject_fail_closed_no_library_write(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Skip me",
        scrub_preview="Should not publish.",
    )
    db.commit()
    prop = reject_promote(
        db,
        prop,
        matter=matter,
        actor_id="owner-1",
        actor_roles=["lawyer"],
        review_note="Not firm-ready",
    )
    db.commit()
    assert prop.status == STATUS_REJECTED
    assert prop.library_item_id is None
    assert list_library_items(db, org_id="org-1") == []
    with pytest.raises(PromoteError):
        approve_promote(
            db,
            prop,
            matter=matter,
            actor_id="owner-1",
            actor_roles=["lawyer"],
        )


def test_file_promote_requires_matter_file(db: Session) -> None:
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    f = File(
        id="file-1",
        org_id="org-1",
        matter_id="matter-1",
        filename="clause.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=12,
        content_hash="abc",
        object_key="local/clause.docx",
        created_by="owner-1",
    )
    db.add(f)
    db.commit()
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="owner-1",
        title="Promote clause.docx",
        source_kind="file",
        source_file_id="file-1",
        collection_key="precedents",
    )
    db.commit()
    assert "clause.docx" in prop.scrub_preview
    with pytest.raises(PromoteError):
        propose_promote(
            db,
            matter=matter,
            org_id="org-1",
            proposed_by="owner-1",
            title="Bad file",
            source_kind="file",
            source_file_id="missing",
        )


def test_default_collections_seeded(db: Session) -> None:
    rows = ensure_default_collections(db, "org-1")
    db.commit()
    keys = {c.key for c in rows}
    assert keys == {"legislation", "forms", "precedents"}
    again = ensure_default_collections(db, "org-1")
    assert len(again) == 3

def test_ensure_does_not_recreate_after_delete(db: Session) -> None:
    rows = ensure_default_collections(db, "org-1")
    db.commit()
    assert len(rows) == 3
    victim = next(r for r in rows if r.key == "forms")
    db.delete(victim)
    db.commit()
    again = ensure_default_collections(db, "org-1")
    db.commit()
    keys = {c.key for c in again}
    assert "forms" not in keys
    assert "legislation" in keys
    assert "precedents" in keys


def test_direct_library_item_crud_local(db: Session) -> None:
    """B6 shelf write path: local LibraryItem CRUD, no RAG, not a matter vault."""
    ensure_default_collections(db, "org-1")
    db.commit()
    coll = get_collection_by_key(db, "org-1", "precedents")
    assert coll is not None
    custom = LibraryCollection(org_id="org-1", key="playbooks", name="Playbooks", description="Firm playbooks")
    db.add(custom)
    db.flush()
    item = LibraryItem(
        org_id="org-1",
        collection_id=custom.id,
        title="NDA checklist",
        summary="Step one",
        body_text="Step one\nStep two",
        source_kind="knowledge",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        rag_indexed=False,
    )
    db.add(item)
    db.commit()
    listed = list_library_items(db, org_id="org-1", collection_key="playbooks")
    assert len(listed) == 1
    got, c = listed[0]
    assert got.title == "NDA checklist"
    assert got.rag_indexed is False
    assert c.key == "playbooks"
    db.delete(got)
    db.delete(custom)
    db.commit()
    assert list_library_items(db, org_id="org-1", collection_key="playbooks") == []


def test_approve_promote_firm_copy_no_matter_link(db: Session) -> None:
    """L2: Approved Library item must not Matter-link or carry Matter metadata."""
    matter = db.get(Matter, "matter-1")
    assert matter is not None
    f = File(
        id="file-l2",
        org_id="org-1",
        matter_id="matter-1",
        filename="playbook.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=99,
        content_hash="l2hash",
        object_key="matter-1/playbook.docx",
        created_by="owner-1",
    )
    db.add(f)
    db.commit()
    prop = propose_promote(
        db,
        matter=matter,
        org_id="org-1",
        proposed_by="lawyer-1",
        title="Promote playbook firm copy",
        source_kind="file",
        source_file_id="file-l2",
        collection_key="precedents",
    )
    db.commit()
    assert prop.matter_id == "matter-1"
    assert prop.source_file_id == "file-l2"

    prop = approve_promote(
        db,
        prop,
        matter=matter,
        actor_id="lawyer-1",
        actor_roles=["lawyer"],
    )
    db.commit()
    assert prop.status == STATUS_APPROVED
    assert prop.library_item_id
    item = db.get(LibraryItem, prop.library_item_id)
    assert item is not None
    assert item.source_matter_id is None
    assert item.source_file_id is None
    # Proposal journal still records matter for audit; shelf row does not.
    assert prop.matter_id == "matter-1"
    coll = db.get(LibraryCollection, item.collection_id)
    payload = item_out(item, coll)
    assert payload["source_matter_id"] is None
    assert payload["source_file_id"] is None
    assert "matter-1" not in str(payload.get("source_matter_id"))
    # No Library row still linked to this matter
    linked = (
        db.query(LibraryItem)
        .filter(LibraryItem.source_matter_id == "matter-1")
        .count()
    )
    assert linked == 0


def test_item_out_omits_matter_link_when_null(db: Session) -> None:
    ensure_default_collections(db, "org-1")
    db.commit()
    coll = get_collection_by_key(db, "org-1", "legislation")
    assert coll is not None
    item = LibraryItem(
        org_id="org-1",
        collection_id=coll.id,
        title="Statute note",
        summary="Local Act summary",
        body_text="Local Act summary",
        source_matter_id=None,
        source_file_id=None,
        source_kind="knowledge",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        rag_indexed=False,
    )
    db.add(item)
    db.commit()
    payload = item_out(item, coll)
    assert payload["source_matter_id"] is None
    assert payload["source_file_id"] is None
