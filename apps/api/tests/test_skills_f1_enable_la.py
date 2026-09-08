"""F1 — Admin firm skill enable/disable persist + Legal Assistant filtering."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.models import Base, Org, Skill, User  # noqa: E402
from donna_api.routers.skills import (  # noqa: E402
    _can_mutate_firm,
    disable_skill,
    enable_skill,
)
from donna_api.skills_exec import (  # noqa: E402
    SkillDenied,
    assert_skill_runnable,
    format_skills_for_la,
    instruction_skills_for_la,
    skills_context_for_la,
)


def _actor(roles: list[str], uid: str = "u1") -> SimpleNamespace:
    return SimpleNamespace(
        id=uid,
        org_id="o1",
        roles=roles,
        has=lambda role, _roles=roles: __import__(
            "donna_api.security", fromlist=["has_at_least"]
        ).has_at_least(_roles, role),
    )


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = SessionLocal()
    org = Org(id="org-1", name="Test")
    user = User(id="user-1", org_id=org.id, email="a@example.com", display_name="A", password_hash="x")
    session.add_all([org, user])
    session.commit()
    try:
        yield session
    finally:
        session.close()


def test_lawyer_cannot_enable_firm_skill(db: Session):
    firm = Skill(
        id="sk-firm",
        slug="firm-tax-basics",
        name="Firm tax",
        enabled=False,
        closed=True,
        description="",
        body="# Tax\n\nAU tax framing.",
        scope="firm",
        builtin=False,
    )
    db.add(firm)
    db.commit()

    lawyer = _actor(["lawyer"], uid="user-1")
    with pytest.raises(HTTPException) as ei:
        enable_skill(firm.id, db=db, actor=lawyer, config={})
    assert ei.value.status_code == 403
    db.refresh(firm)
    assert firm.enabled is False


def test_admin_enable_disable_persists(db: Session):
    firm = Skill(
        id="sk-firm",
        slug="firm-gst-basics",
        name="Firm GST",
        enabled=False,
        closed=True,
        description="",
        body="# GST\n\nGST signals.",
        scope="firm",
        builtin=False,
    )
    db.add(firm)
    db.commit()

    admin = _actor(["app_admin"], uid="user-1")
    assert _can_mutate_firm(admin) is True
    out = enable_skill(firm.id, db=db, actor=admin, config={})
    assert out["skill"]["enabled"] is True
    db.refresh(firm)
    assert firm.enabled is True

    out2 = disable_skill(firm.id, db=db, actor=admin, config={})
    assert out2["skill"]["enabled"] is False
    db.refresh(firm)
    assert firm.enabled is False


def test_la_filters_disabled_firm_skills(db: Session):
    on = Skill(
        id="sk-on",
        slug="firm-privacy-basics",
        name="Privacy on",
        enabled=True,
        closed=True,
        body="---\nid: firm-privacy-basics\n---\n\n# Privacy\n\nAPP-oriented review.",
        scope="firm",
        builtin=False,
    )
    off = Skill(
        id="sk-off",
        slug="firm-tax-basics",
        name="Tax off",
        enabled=False,
        closed=True,
        body="# Tax\n\nShould not appear.",
        scope="firm",
        builtin=False,
    )
    system = Skill(
        id="sk-sys",
        slug="read_matter_files",
        name="Read matter files",
        enabled=True,
        closed=True,
        body="# system tool",
        scope="system",
        builtin=True,
    )
    db.add_all([on, off, system])
    db.commit()

    usable = instruction_skills_for_la(db, actor_id="user-1")
    slugs = {s.slug for s in usable}
    assert "firm-privacy-basics" in slugs
    assert "firm-tax-basics" not in slugs
    assert "read_matter_files" not in slugs  # system tools via schemas, not instruction inject

    block = skills_context_for_la(db, actor_id="user-1")
    assert "Privacy" in block or "APP-oriented" in block
    assert "Should not appear" not in block
    assert "Enabled skills" in block


def test_assert_skill_runnable_denies_disabled():
    skill = SimpleNamespace(slug="firm-tax-basics", enabled=False, name="Tax")
    with pytest.raises(SkillDenied) as ei:
        assert_skill_runnable(skill, _actor(["lawyer"]), {})
    assert "disabled" in str(ei.value).lower()


def test_format_skills_strips_front_matter():
    skill = SimpleNamespace(
        slug="firm-x",
        name="Firm X",
        scope="firm",
        builtin=False,
        enabled=True,
        body="---\nid: firm-x\nname: Firm X\n---\n\n# Instructions\n\nDo the thing.",
        description="",
    )
    text = format_skills_for_la([skill])
    assert "Do the thing" in text
    assert "id: firm-x" not in text
