"""L3: direct Library file upload + browse (library store paths; no Matter link)."""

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

from donna_api.library_store import persist_library_item_bytes  # noqa: E402
from donna_api.models import Base, LibraryCollection, LibraryItem, Org, User  # noqa: E402
from donna_api.promote import ensure_default_collections, item_out, list_library_items  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    lawyer = User(id="lawyer-1", org_id=org.id, email="l@example.com", display_name="Lawyer", password_hash="x")
    session.add_all([org, lawyer])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_direct_upload_item_has_no_matter_link(db: Session) -> None:
    """L2 firm-wide: uploaded Library items must not carry Matter FKs."""
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "precedents")
    item = LibraryItem(
        org_id="org-1",
        collection_id=coll.id,
        title="Firm NDA template.pdf",
        summary="upload",
        body_text="",
        source_matter_id=None,
        source_file_id=None,
        source_kind="upload",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        rag_indexed=False,
        filename="Firm NDA template.pdf",
        mime="application/pdf",
        byte_size=12,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    assert item.source_matter_id is None
    assert item.source_file_id is None
    assert item.source_kind == "upload"
    payload = item_out(item, coll)
    assert payload["source_matter_id"] is None
    assert payload["source_file_id"] is None
    assert payload["filename"] == "Firm NDA template.pdf"


def test_persist_upload_uses_library_store_paths(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "forms")
    item = LibraryItem(
        id="item-up-1",
        org_id="org-1",
        collection_id=coll.id,
        title="clause.txt",
        source_kind="upload",
        source_matter_id=None,
        source_file_id=None,
        created_by="lawyer-1",
        approved_by="lawyer-1",
    )
    db.add(item)
    db.commit()

    cfg = {
        "s3": {
            "endpoint": "http://minio:9000",
            "region": "us-east-1",
            "bucket": "donna",
            "access_key": "donna",
            "secret_key": "donna-donna",
            "secure": False,
            "prefix": "vault",
        }
    }
    recorded: dict = {}

    def fake_put(target, config, *, org_id, collection_id, item_id, data, mime="text/plain", filename="body.txt", matter_row=None):
        recorded["prefix"] = target.prefix
        recorded["bucket"] = target.bucket
        recorded["org_id"] = org_id
        recorded["collection_id"] = collection_id
        recorded["item_id"] = item_id
        recorded["filename"] = filename
        full = f"{target.prefix.rstrip('/')}/{org_id}/{collection_id}/{item_id}-{filename}"
        recorded["full"] = full
        return full

    monkeypatch.setattr("donna_api.library_store.put_library_bytes", fake_put)
    monkeypatch.setattr("donna_api.library_store.store_configured", lambda _c: True)

    full = persist_library_item_bytes(
        db,
        cfg,
        item,
        b"indemnity clause",
        mime="text/plain",
        filename="clause.txt",
    )
    assert full.startswith("library/")
    assert "vault" not in full.split("/")[0]
    assert recorded["prefix"] == "library"
    assert item.object_key == full
    assert item.object_bucket == "donna"
    assert item.filename == "clause.txt"
    assert item.byte_size == len(b"indemnity clause")
    # still no Matter link after store write
    assert item.source_matter_id is None
    assert item.source_file_id is None


def test_browse_lists_uploaded_files_in_collection(db: Session) -> None:
    cols = ensure_default_collections(db, "org-1")
    forms = next(c for c in cols if c.key == "forms")
    precedents = next(c for c in cols if c.key == "precedents")
    a = LibraryItem(
        org_id="org-1",
        collection_id=forms.id,
        title="A",
        filename="a.txt",
        source_kind="upload",
        object_key="library/org-1/forms/a-a.txt",
        object_bucket="donna",
        byte_size=3,
    )
    b = LibraryItem(
        org_id="org-1",
        collection_id=precedents.id,
        title="B",
        filename="b.txt",
        source_kind="upload",
        object_key="library/org-1/precedents/b-b.txt",
        object_bucket="donna",
        byte_size=3,
    )
    db.add_all([a, b])
    db.commit()
    rows = list_library_items(db, org_id="org-1", collection_key="forms")
    assert len(rows) == 1
    item, coll = rows[0]
    assert coll.key == "forms"
    assert item.filename == "a.txt"
    assert item.object_key.startswith("library/")
    assert item.source_matter_id is None


def test_text_publish_endpoint_removed() -> None:
    """F6 DoD: scrap text publish — POST .../items gone; file upload path remains."""
    from donna_api.routers.libraries import router

    routes = []
    for r in router.routes:
        methods = getattr(r, "methods", None) or set()
        path = getattr(r, "path", "")
        routes.append((path, frozenset(methods)))

    assert ("/libraries/collections/{key}/items", frozenset({"POST"})) not in [
        (path, methods) for path, methods in routes
    ]
    # No POST on .../items under any method set that includes POST
    assert not any(
        path == "/libraries/collections/{key}/items" and "POST" in methods
        for path, methods in routes
    )
    assert any(
        path == "/libraries/collections/{key}/files" and "POST" in methods
        for path, methods in routes
    )
