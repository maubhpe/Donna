"""OF2: produce harden — CSV, Matter fields, Library template fill → Matter Outputs only."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.models import Base, LibraryItem, Matter, Org, Output, User  # noqa: E402
from donna_api.office_produce import (  # noqa: E402
    CSV_MIME,
    fill_docx_template,
    produce_csv,
    produce_docx,
    produce_office,
)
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
    matter = Matter(
        id="m-1",
        org_id=org.id,
        title="Acme v Beta",
        client_name="Acme Pty Ltd",
        description="Commercial dispute",
        owner_id=lawyer.id,
    )
    session.add_all([org, lawyer, matter])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_produce_csv_bytes() -> None:
    data, mime, name = produce_office(
        kind="csv",
        title="Export",
        headers=["A", "B"],
        rows=[["1", "2"]],
        filename="grid",
    )
    assert name == "grid.csv"
    assert "csv" in mime
    text = data.decode("utf-8-sig")
    assert "A,B" in text.replace(" ", "")
    assert "1,2" in text.replace(" ", "")
    assert produce_csv(headers=["X"], rows=[["y"]])[:3] == b"\xef\xbb\xbf"


def test_fill_uses_matter_fields_without_agent_fields(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "forms")
    template = produce_docx(title="Form", body="Client: {{client_name}}\nMatter: {{matter_title}}")
    item = LibraryItem(
        id="tmpl-1",
        org_id="org-1",
        collection_id=coll.id,
        title="form.docx",
        summary="template",
        body_text="",
        source_kind="upload",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        filename="NDA-Form.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=len(template),
        object_key="org-1/forms/tmpl-1/NDA-Form.docx",
        object_bucket="donna",
    )
    db.add(item)
    db.commit()
    monkeypatch.setattr(
        "donna_api.library_store.read_library_item_bytes",
        lambda *_a, **_k: template,
    )
    # Avoid real MinIO; force local fallback store
    monkeypatch.setattr(
        "donna_api.s3store.put_bytes",
        lambda *_a, **_k: (_ for _ in ()).throw(Exception("no store")),
    )
    box = Sandbox(
        db,
        config={"s3": {}, "paths": {"data": "/tmp/donna-of2-test"}},
        matter_id="m-1",
        org_id="org-1",
        actor_id="lawyer-1",
    )
    result = box.produce_office(format="docx", template_item_id="tmpl-1")
    assert result.ok, result.error
    assert result.data.get("library_mutated") is False
    assert result.data.get("template_filename") == "NDA-Form.docx"
    assert "NDA-Form.docx" in (result.data.get("cite_template") or "")
    assert result.data.get("filename", "").endswith(".docx")
    # Library object_key unchanged
    db.refresh(item)
    assert item.object_key == "org-1/forms/tmpl-1/NDA-Form.docx"
    # Output is Matter-scoped
    out = db.query(Output).filter(Output.matter_id == "m-1").one()
    assert out.matter_id == "m-1"
    assert (out.object_key or "").startswith("local:") or "/outputs/" in (out.object_key or "")


def test_agent_fields_override_matter_defaults() -> None:
    template = produce_docx(title="Form", body="Party: {{party_name}}")
    filled = fill_docx_template(template, {"party_name": "Override Co"})
    with zipfile.ZipFile(io.BytesIO(filled)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    assert "Override Co" in xml
