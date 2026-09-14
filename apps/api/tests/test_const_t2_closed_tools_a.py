"""CONST-T2: closed tools baseline A (PDF/sidecar) + forever bash deny."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))

from donna_api.models import Base, Matter, Org, Output, Skill, User  # noqa: E402
from donna_api.pdf_closed import (  # noqa: E402
    fill_pdf_bytes,
    inspect_pdf_bytes,
    is_library_path,
    make_acroform_pdf,
    render_pdf_page_bytes,
)
from donna_api.sandbox import Sandbox  # noqa: E402
from donna_harness.loop import closed_tools_catalog  # noqa: E402
from donna_harness.policy import (  # noqa: E402
    CLOSED_TOOLS,
    ToolDenied,
    assert_closed_tool,
)


NEW_CLOSED = {
    "inspect_pdf_form",
    "fill_pdf_form",
    "ocr_document",
    "render_pdf_page",
    "run_sidecar",
}


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(
        id="u-1",
        org_id=org.id,
        email="l@example.com",
        display_name="Lawyer",
        password_hash="x",
    )
    matter = Matter(
        id="m-1",
        org_id=org.id,
        title="Matter",
        client_name="Acme",
        description="",
        owner_id=user.id,
        status="open",
    )
    session.add_all([org, user, matter])
    for slug in NEW_CLOSED | {"produce_office", "write_output"}:
        session.add(
            Skill(
                slug=slug,
                name=slug,
                enabled=True,
                closed=True,
                description=slug,
                builtin=True,
                scope="system",
            )
        )
    session.commit()
    yield session
    session.close()


def test_new_tools_in_closed_and_catalog() -> None:
    assert NEW_CLOSED <= CLOSED_TOOLS
    names = {r["name"] for r in closed_tools_catalog()}
    assert NEW_CLOSED <= names
    for tool in NEW_CLOSED:
        assert assert_closed_tool(tool, {tool}) == tool


def test_unknown_tool_denied() -> None:
    with pytest.raises(ToolDenied) as ei:
        assert_closed_tool("not_a_real_tool", set(CLOSED_TOOLS))
    assert "unknown" in str(ei.value).lower()


def test_bash_forever_denied() -> None:
    for name in ("bash", "bash_sandbox"):
        with pytest.raises(ToolDenied) as ei:
            assert_closed_tool(name, {"bash", "bash_sandbox", "fill_pdf_form"})
        assert "forever" in str(ei.value).lower() or "bash" in str(ei.value).lower()


def test_library_path_helper() -> None:
    assert is_library_path("org/library/forms/x.pdf")
    assert is_library_path("library/foo")
    assert not is_library_path("m-1/outputs/abc/filled.pdf")


def test_inspect_and_fill_roundtrip_bytes() -> None:
    raw = make_acroform_pdf({"client_name": ""})
    info = inspect_pdf_bytes(raw)
    assert info["field_count"] >= 1
    assert any(f["name"] == "client_name" for f in info["fields"])
    filled = fill_pdf_bytes(raw, {"client_name": "Acme Pty Ltd"})
    after = inspect_pdf_bytes(filled)
    assert after["text_fields"].get("client_name") == "Acme Pty Ltd"


def test_render_pdf_page_png() -> None:
    raw = make_acroform_pdf()
    png = render_pdf_page_bytes(raw, page_index=0, scale=1.0)
    assert png[:8] == bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])



def test_fill_under_outputs_library_path_rejected(db: Session) -> None:
    box = Sandbox(db, config={"paths": {"data": "./data"}}, matter_id="m-1", actor_id="u-1", org_id="org-1")
    pdf = make_acroform_pdf({"client_name": ""})
    denied = box.invoke(
        "fill_pdf_form",
        pdf_bytes=pdf,
        fields={"client_name": "Acme"},
        dest_path="library/forms/out.pdf",
    )
    assert denied.ok is False
    assert "library" in denied.error.lower()

    ok = box.invoke(
        "fill_pdf_form",
        pdf_bytes=pdf,
        fields={"client_name": "Acme"},
        filename="filled-client.pdf",
    )
    assert ok.ok is True, ok.error
    assert ok.data.get("filename") == "filled-client.pdf"
    assert ok.data.get("library_mutated") is False
    # Landed as Matter Output row
    rec = db.get(Output, ok.data["id"])
    assert rec is not None
    assert rec.matter_id == "m-1"
    key = (rec.object_key or "").replace("\\", "/")
    assert "library" not in key.lower()
    assert "/outputs/" in key or key.startswith("local:")


def test_ocr_fail_closed(db: Session) -> None:
    box = Sandbox(db, config={}, matter_id="m-1", actor_id="u-1", org_id="org-1")
    result = box.invoke("ocr_document", file_id="missing")
    assert result.ok is False
    assert "OCR worker not configured" in result.error


def test_run_sidecar_empty_allowlist_denies(db: Session) -> None:
    box = Sandbox(
        db,
        config={"sidecar": {"allowlist": []}},
        matter_id="m-1",
        actor_id="u-1",
        org_id="org-1",
    )
    result = box.invoke("run_sidecar", binary="docling")
    assert result.ok is False
    assert "empty allowlist" in result.error.lower()


def test_run_sidecar_unknown_binary_denied(db: Session) -> None:
    box = Sandbox(db, config={}, matter_id="m-1", actor_id="u-1", org_id="org-1")
    result = box.invoke("run_sidecar", binary="bash")
    assert result.ok is False
    assert "allowlist" in result.error.lower()


def test_sandbox_bash_invoke_denied(db: Session) -> None:
    box = Sandbox(db, config={}, matter_id="m-1", actor_id="u-1", org_id="org-1")
    for name in ("bash", "bash_sandbox"):
        result = box.invoke(name, command="echo hi")
        assert result.ok is False
        assert "forever" in result.error.lower() or "bash" in result.error.lower()
