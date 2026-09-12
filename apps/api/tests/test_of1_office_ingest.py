"""OF1: Library/Matter Office+PDF extract into body_text + lazy read_file."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.ingest import text_from_bytes  # noqa: E402
from donna_api.models import (  # noqa: E402
    Base,
    File,
    LibraryCollection,
    LibraryItem,
    Matter,
    Org,
    User,
)
from donna_api.office_produce import produce_docx  # noqa: E402
from donna_api.promote import ensure_default_collections  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    lawyer = User(
        id="lawyer-1",
        org_id=org.id,
        email="l@example.com",
        display_name="Lawyer",
        password_hash="x",
    )
    matter = Matter(id="m-1", org_id=org.id, title="Matter", client_name="C", owner_id=lawyer.id)
    session.add_all([org, lawyer, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_text_from_bytes_docx_not_metadata_only() -> None:
    data = produce_docx(title="NDA", body="Indemnity notice within fourteen days is preferred.")
    text = text_from_bytes("nda.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", data)
    assert "fourteen days" in text.lower()
    assert "bytes)" not in text


def test_library_upload_path_sets_body_via_ingest(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate upload extract: Office bytes → body_text with real words."""
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "forms")
    data = produce_docx(title="Form", body="Plaintiff name and defendant venue clause.")
    body = text_from_bytes("form.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", data)
    item = LibraryItem(
        id="lib-1",
        org_id="org-1",
        collection_id=coll.id,
        title="form.docx",
        summary=body[:800],
        body_text=body,
        source_kind="upload",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        filename="form.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=len(data),
        object_key="org-1/forms/lib-1/form.docx",
        object_bucket="donna",
    )
    db.add(item)
    db.commit()
    assert "plaintiff" in (item.body_text or "").lower()
    assert "bytes)" not in (item.body_text or "")


def test_read_file_lazy_library_extract(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "precedents")
    data = produce_docx(title="Prec", body="Confidentiality survives termination for five years.")
    item = LibraryItem(
        id="lib-lazy-1",
        org_id="org-1",
        collection_id=coll.id,
        title="prec.docx",
        summary="prec.docx (application/vnd..., 1234 bytes)",
        body_text="",  # metadata-era upload
        source_kind="upload",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        filename="prec.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=len(data),
        object_key="org-1/precedents/lib-lazy-1/prec.docx",
        object_bucket="donna",
    )
    db.add(item)
    db.commit()

    monkeypatch.setattr(
        "donna_api.library_store.read_library_item_bytes",
        lambda *_a, **_k: data,
    )
    box = Sandbox(
        db,
        config={"s3": {"endpoint": "http://127.0.0.1:9000"}},
        matter_id="m-1",
        org_id="org-1",
        library_retrieval=True,
        library_key="precedents",
    )
    result = box.read_file(file_id="lib-lazy-1")
    assert result.ok
    assert "five years" in (result.data.get("text") or "").lower()
    assert "bytes)" not in (result.data.get("text") or "")
    db.refresh(item)
    assert "five years" in (item.body_text or "").lower()


def test_read_file_lazy_matter_extract(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    data = produce_docx(title="MatterDoc", body="Matter vault clause about discovery schedule.")
    rec = File(
        id="file-lazy-1",
        org_id="org-1",
        matter_id="m-1",
        filename="matter.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=len(data),
        content_hash="abc",
        object_key="m-1/matter.docx",
        created_by="lawyer-1",
    )
    db.add(rec)
    db.commit()

    monkeypatch.setattr(
        "donna_api.s3store.get_bytes",
        lambda *_a, **_k: data,
    )
    monkeypatch.setattr(
        "donna_api.s3store.target_from_row",
        lambda *_a, **_k: MagicMock(),
    )
    box = Sandbox(db, config={"s3": {"endpoint": "http://127.0.0.1:9000"}}, matter_id="m-1", org_id="org-1")
    result = box.read_file(file_id="file-lazy-1")
    assert result.ok
    assert "discovery schedule" in (result.data.get("text") or "").lower()
