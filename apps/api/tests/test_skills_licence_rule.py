"""T1b: Skill import licence rule matches product-rules.md › Licences."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
for p in (ROOT, REPO / "packages" / "shared-py", REPO / "packages" / "harness", REPO / "packages" / "skills"):
    sys.path.insert(0, str(p))

from donna_skills.license import (  # noqa: E402
    ALLOWED,
    BLOCKED,
    WARN,
    LicenseDenied,
    assert_allowed_license,
    classify_license,
    normalize_approvals,
)
from donna_skills.pack import parse_local_pack_files, parse_local_pack_markdown  # noqa: E402

ALLOWED_IDS = ["MIT", "BSD-2-Clause", "BSD-3-Clause", "BSD", "0BSD", "Apache-2.0", "Apache 2.0", "MIT OR GPL-3.0"]
AGPL_IDS = ["AGPL-3.0", "AGPL-3.0-only", "AGPL-3.0-or-later", "agpl"]
WARN_IDS = {
    "GPL": "GPL-3.0-only",
    "GPL+": "GPL-2.0+",
    "LGPL": "LGPL-3.0",
    "MPL": "MPL-2.0",
    "EPL": "EPL-2.0",
    "SSPL": "SSPL-1.0",
    "BUSL": "BUSL-1.1",
    "unknown": "Some-Custom-Licence",
    "proprietary": "Proprietary",
    "missing": "",
}


def _skill(slug: str, lic: str | None, extra: str = "") -> str:
    lines = ["---", f"id: {slug}", f"name: {slug}"]
    if lic is not None:
        lines.append(f"license: {lic!r}" if lic else "license: ''")
    if extra:
        lines.append(extra)
    return "\n".join(lines) + "\n---\n\n# Body\n"


@pytest.mark.parametrize("lic", ALLOWED_IDS)
def test_allowed_class_imports(lic: str) -> None:
    assert classify_license(lic)[0] == ALLOWED
    pack = parse_local_pack_markdown(_skill("ok-skill", lic))
    assert pack["skills"][0]["slug"] == "ok-skill"


@pytest.mark.parametrize("approved", [False, True])
@pytest.mark.parametrize("lic", AGPL_IDS)
def test_agpl_always_blocked_even_with_approval(lic: str, approved: bool) -> None:
    approvals = frozenset({"agpl-skill"}) if approved else frozenset()
    with pytest.raises(LicenseDenied) as ei:
        parse_local_pack_markdown(_skill("agpl-skill", lic), approvals)
    assert ei.value.klass == BLOCKED
    assert "AGPL" in str(ei.value)
    assert "approval does not apply" in str(ei.value)
    with pytest.raises(LicenseDenied):
        assert_allowed_license(lic, skill_slug="agpl-skill", approved=True)


@pytest.mark.parametrize("name,lic", list(WARN_IDS.items()))
def test_warn_class_blocked_without_approval(name: str, lic: str) -> None:
    assert classify_license(lic)[0] == WARN
    with pytest.raises(LicenseDenied) as ei:
        parse_local_pack_markdown(_skill("warn-skill", lic if name != "missing" else None))
    exc = ei.value
    assert exc.klass == WARN
    msg = str(exc)
    # Admin-facing: names the licence (when present) and how to approve.
    if lic:
        assert lic in msg
    assert "skills.licence_approvals" in msg and "'warn-skill'" in msg
    assert "user's yes" in msg
    # User-facing: plain language, no SPDX names or setting keys.
    um = exc.user_message
    assert "Administrator" in um
    for jargon in ("SPDX", "GPL", "MPL", "EPL", "SSPL", "licence_approvals", "license"):
        assert jargon not in um


@pytest.mark.parametrize("name,lic", list(WARN_IDS.items()))
def test_warn_class_allowed_with_per_skill_approval(name: str, lic: str) -> None:
    md = _skill("warn-skill", lic if name != "missing" else None)
    pack = parse_local_pack_markdown(md, frozenset({"warn-skill"}))
    assert pack["skills"][0]["slug"] == "warn-skill"
    # Approval is per Skill: another Skill id does not unlock it.
    with pytest.raises(LicenseDenied):
        parse_local_pack_markdown(md, frozenset({"other-skill"}))


def test_lgpl_unchanged_dependency_passes_without_approval() -> None:
    pack = parse_local_pack_markdown(_skill("lgpl-dep", "LGPL-2.1-only", "license_modified: false"))
    assert pack["skills"][0]["slug"] == "lgpl-dep"
    # British spelling of the key works too.
    parse_local_pack_markdown(_skill("lgpl-dep2", "LGPL-3.0", "licence_modified: no"))


def test_lgpl_unchanged_flag_inherited_from_pack_manifest() -> None:
    files = [
        {"name": "pack.yaml", "content": "license: LGPL-3.0\nlicense_modified: false\nname: p\n"},
        {"name": "a/SKILL.md", "content": "---\nid: alpha\nname: Alpha\n---\n\n# A\n"},
    ]
    assert parse_local_pack_files(files)["skills"][0]["slug"] == "alpha"


@pytest.mark.parametrize("approved", [False, True])
def test_lgpl_modified_blocked_until_approved(approved: bool) -> None:
    md = _skill("lgpl-mod", "LGPL-3.0", "license_modified: true")
    if approved:
        assert parse_local_pack_markdown(md, frozenset({"lgpl-mod"}))["skills"][0]["slug"] == "lgpl-mod"
    else:
        with pytest.raises(LicenseDenied) as ei:
            parse_local_pack_markdown(md)
        assert ei.value.klass == WARN


def test_lgpl_ambiguous_treated_as_warn() -> None:
    with pytest.raises(LicenseDenied) as ei:
        parse_local_pack_markdown(_skill("lgpl-amb", "LGPL-3.0"))
    assert ei.value.klass == WARN
    assert "license_modified: false" in str(ei.value)
    assert parse_local_pack_markdown(_skill("lgpl-amb", "LGPL-3.0"), frozenset({"lgpl-amb"}))


def test_normalize_approvals_shapes() -> None:
    assert normalize_approvals(None) == frozenset()
    assert normalize_approvals([]) == frozenset()
    assert normalize_approvals(["A", " b "]) == {"a", "b"}
    assert normalize_approvals('["x","Y"]') == {"x", "y"}
    assert normalize_approvals("x, y") == {"x", "y"}


# --- API: override sources + Admin vs User messages ----------------------------------------


@pytest.fixture()
def api_db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from donna_api import models as M

    engine = create_engine("sqlite:///:memory:", future=True)
    M.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, future=True)()
    db.add(M.Org(id="org", name="F"))
    db.add(M.User(id="admin", org_id="org", email="a@example.com", display_name="A", password_hash="x"))
    db.add(M.User(id="law", org_id="org", email="l@example.com", display_name="L", password_hash="x"))
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _import(db, uid: str, roles: list[str], md: str, config: dict | None = None):
    from donna_api import models as M
    from donna_api.deps import Actor
    from donna_api.routers import skills

    actor = Actor(db.get(M.User, uid), roles, True)
    return skills.import_skill(skills.ImportIn(markdown=md), db, actor, config or {})


def test_api_user_sees_plain_words_admin_sees_licence(api_db) -> None:
    from fastapi import HTTPException

    md = _skill("gpl-skill", "GPL-3.0-only")
    with pytest.raises(HTTPException) as ei:
        _import(api_db, "law", ["lawyer"], md)
    assert "GPL" not in ei.value.detail and "Administrator" in ei.value.detail
    with pytest.raises(HTTPException) as ei:
        _import(api_db, "admin", ["lawyer", "app_admin"], md)
    assert "GPL-3.0-only" in ei.value.detail and "skills.licence_approvals" in ei.value.detail


def test_api_approval_from_admin_settings_store(api_db) -> None:
    from donna_api.models import SystemSetting

    api_db.add(SystemSetting(key="skills.licence_approvals", value='["gpl-skill"]'))
    api_db.commit()
    out = _import(api_db, "law", ["lawyer"], _skill("gpl-skill", "GPL-3.0-only"))
    assert out["skill"]["slug"] == "gpl-skill"


def test_api_approval_from_config(api_db) -> None:
    cfg = {"skills": {"licence_approvals": ["mpl-skill"]}}
    out = _import(api_db, "law", ["lawyer"], _skill("mpl-skill", "MPL-2.0"), cfg)
    assert out["skill"]["slug"] == "mpl-skill"


def test_api_agpl_refused_even_when_listed(api_db) -> None:
    from fastapi import HTTPException

    from donna_api.models import SystemSetting

    api_db.add(SystemSetting(key="skills.licence_approvals", value='["agpl-skill"]'))
    api_db.commit()
    with pytest.raises(HTTPException) as ei:
        _import(api_db, "law", ["lawyer"], _skill("agpl-skill", "AGPL-3.0"),
                {"skills": {"licence_approvals": ["agpl-skill"]}})
    assert "AGPL" not in ei.value.detail and "aren't allowed" in ei.value.detail


def test_config_example_has_empty_approvals() -> None:
    import yaml

    cfg = yaml.safe_load((REPO / "config" / "donna.yaml.example").read_text(encoding="utf-8"))
    assert cfg["skills"]["licence_approvals"] == []
