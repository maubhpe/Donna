"""CONST-T4: Fill → Matter Outputs only; Preview/Fill docs + composer chip locks."""

from __future__ import annotations

import re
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
from donna_api.pdf_closed import is_library_path, make_acroform_pdf  # noqa: E402
from donna_api.sandbox import Sandbox  # noqa: E402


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
    for slug in ("fill_pdf_form", "inspect_pdf_form", "produce_office", "write_output"):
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


def test_fill_pdf_form_lands_matter_outputs_only(db: Session, tmp_path: Path) -> None:
    box = Sandbox(
        db,
        config={"paths": {"data": str(tmp_path)}},
        matter_id="m-1",
        actor_id="u-1",
        org_id="org-1",
    )
    pdf = make_acroform_pdf({"client_name": ""})
    result = box.invoke(
        "fill_pdf_form",
        pdf_bytes=pdf,
        fields={"client_name": "Acme Pty Ltd"},
        filename="client-filled.pdf",
    )
    assert result.ok is True, result.error
    assert result.data.get("library_mutated") is False
    assert result.data.get("download_url", "").startswith("/v1/outputs/")
    key = (result.data.get("object_key") or "").replace("\\", "/")
    assert not is_library_path(key)
    rec = db.get(Output, result.data["id"])
    assert rec is not None
    assert rec.matter_id == "m-1"
    assert rec.filename == "client-filled.pdf"


def test_t4_docs_chip_and_bytes_locks() -> None:
    root = Path(__file__).resolve().parents[3]
    product = (root / "docs" / "internal" / "product-ui.md").read_text()
    assert "**Fill PDF Form**" in product and "**Preview** is not a chip" in product
    assert "Debug is toolbar chrome" in product
    api = (root / "docs" / "api-surfaces.md").read_text()
    assert "/bytes" in api
    assert "fill_pdf_form" in api
    assert "POST /v1/tools/invoke" in api or "tools/invoke" in api
    la = (root / "apps" / "web-next" / "lib" / "legal-assistant.tsx").read_text()
    # Five-chip rule (product-rules.md → Composer chips, 0.5.4): order in the composer matches.
    rules = (root / "docs" / "internal" / "product-rules.md").read_text()
    rule_list = rules.split("## Composer chips", 1)[1].split("## ", 1)[0]
    expected = re.findall(r"^\d+\. \*\*(.+?)\*\*", rule_list, flags=re.M)
    assert expected == ["Prompts", "Playbook", "Workflow", "Use Library", "Fill PDF Form"]
    chips = la.split('aria-label="Quick actions"', 1)[1].split("chat-composer-box", 1)[0]
    found = re.findall(r'aria-label="(Prompts|Playbook|Workflow|Use Library|Fill PDF Form)"', chips)
    assert found == expected
    # Preview is not a chip and has no composer button (sheet parked in code).
    assert 'aria-label="Preview"' not in la
    assert "Debug: {" in la or 'Debug: {debugOn' in la
    # Debug must remain toolbar chrome, not a donna-select-chip labelled Debug
    assert "aria-label=\"Debug\"" not in la or 'className="donna-select-chip"\n            aria-label="Debug"' not in la
