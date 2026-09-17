"""TU1: System Tools catalogs closed tools incl. produce_office; NL aliases + template_name."""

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
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "skills"))

from donna_api.models import Base, LibraryItem, Matter, Org, User  # noqa: E402
from donna_api.office_produce import produce_docx  # noqa: E402
from donna_api.promote import ensure_default_collections  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402
from donna_harness.graphs import _CLOSED_TOOL_POLICY  # noqa: E402
from donna_harness.loop import closed_tool_schemas, closed_tools_catalog  # noqa: E402
from donna_harness.policy import (  # noqa: E402
    CLOSED_TOOLS,
    assert_closed_tool,
    resolve_tool,
)


def test_closed_tools_catalog_includes_produce_office() -> None:
    names = {row["name"] for row in closed_tools_catalog()}
    assert CLOSED_TOOLS <= names
    assert "produce_office" in names
    assert "vault_search" in names
    assert "write_output" in names


def test_nl_aliases_resolve_to_produce_office() -> None:
    for alias in ("fill_form", "fill_template", "form_fill", "draft_docx", "draft_office", "produce_docx"):
        assert resolve_tool(alias) == "produce_office"


def test_produce_office_enabled_via_own_skill_or_write_deliverable() -> None:
    assert assert_closed_tool("produce_office", {"produce_office"}) == "produce_office"
    assert assert_closed_tool("fill_form", {"write_deliverable"}) == "produce_office"
    names = {s["function"]["name"] for s in closed_tool_schemas({"produce_office"})}
    assert "produce_office" in names
    assert "fill_form" in names


def test_closed_tool_policy_mentions_form_fill() -> None:
    assert "produce_office" in _CLOSED_TOOL_POLICY
    assert "form_f8" in _CLOSED_TOOL_POLICY or "Form-Template" in _CLOSED_TOOL_POLICY
    assert "natural-language" in _CLOSED_TOOL_POLICY.lower() or "natural language" in _CLOSED_TOOL_POLICY.lower() or "need not name" in _CLOSED_TOOL_POLICY


def test_produce_office_skill_pack_on_disk() -> None:
    root = Path(__file__).resolve().parents[3] / "packages" / "tools" / "donna_tools" / "packs" / "produce_office" / "SKILL.md"
    assert root.is_file()
    text = root.read_text(encoding="utf-8")
    assert "produce_office" in text
    assert "form_f8" in text or "Form-Template" in text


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


def test_resolve_template_by_name_form_f8(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ensure_default_collections(db, "org-1")
    coll = next(c for c in cols if c.key == "forms")
    template = produce_docx(title="Form", body="Client: {{client_name}}")
    item = LibraryItem(
        id="tmpl-f8",
        org_id="org-1",
        collection_id=coll.id,
        title="form_f8",
        summary="template",
        body_text="",
        source_kind="upload",
        created_by="lawyer-1",
        approved_by="lawyer-1",
        filename="form_f8.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        byte_size=len(template),
        object_key="org-1/forms/tmpl-f8/form_f8.docx",
        object_bucket="donna",
    )
    db.add(item)
    db.commit()
    monkeypatch.setattr(
        "donna_api.library_store.read_library_item_bytes",
        lambda *_a, **_k: template,
    )
    monkeypatch.setattr(
        "donna_api.s3store.put_bytes",
        lambda *_a, **_k: (_ for _ in ()).throw(Exception("no store")),
    )
    box = Sandbox(
        db,
        config={"s3": {}, "paths": {"data": "/tmp/donna-tu1-test"}},
        matter_id="m-1",
        org_id="org-1",
        actor_id="lawyer-1",
    )
    result = box.produce_office(format="docx", template_name="form_f8")
    assert result.ok, result.error
    assert result.data.get("template_filename") == "form_f8.docx"
    assert result.data.get("library_mutated") is False
