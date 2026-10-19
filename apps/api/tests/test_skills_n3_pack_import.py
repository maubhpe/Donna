"""N3 thin local skill pack import — SPDX allowlist, fail closed."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "skills"))

from donna_skills.license import (  # noqa: E402
    ALLOWED_SPDX,
    LicenseDenied,
    assert_allowed_license,
    normalize_spdx,
)
from donna_skills.pack import (  # noqa: E402
    parse_local_pack_files,
    parse_local_pack_markdown,
    parse_skill_md,
)


MIT_SKILL = """---
id: demo_mit
name: Demo MIT skill
license: MIT
enabled_default: false
requires_egress: false
tools: []
---

# Demo MIT skill

Local-only closed instructions.
"""

MISSING_LICENSE = """---
id: demo_no_lic
name: Demo missing license
enabled_default: false
---

# No license
"""

AGPL_SKILL = """---
id: demo_agpl
name: Demo AGPL skill
license: AGPL-3.0
enabled_default: false
---

# AGPL
"""


def test_normalize_spdx_aliases():
    assert normalize_spdx("MIT") == "MIT"
    assert normalize_spdx("Apache 2.0") == "Apache-2.0"
    assert normalize_spdx("BSD-2-Clause") == "BSD-2-Clause"
    assert normalize_spdx("bsd-3-clause") == "BSD-3-Clause"
    assert normalize_spdx("") is None
    assert normalize_spdx("Proprietary") == ""
    # product-rules: MIT, BSD and Apache-2.0 need no stop.
    assert {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"} <= ALLOWED_SPDX
    # PM: Boost (BSL-1.0) and 0BSD pass; BSD-4-Clause needs approval.
    assert all(x in {"MIT", "BSL-1.0"} or x.startswith("Apache") or "BSD" in x for x in ALLOWED_SPDX)
    assert {"BSL-1.0", "0BSD"} <= ALLOWED_SPDX and "BSD-4-Clause" not in ALLOWED_SPDX


def test_accept_mit_skill_markdown():
    pack = parse_local_pack_markdown(MIT_SKILL)
    assert len(pack["skills"]) == 1
    skill = pack["skills"][0]
    assert skill["slug"] == "demo_mit"
    assert skill["license"] == "MIT"
    assert assert_allowed_license("MIT") == "MIT"


def test_reject_missing_license():
    with pytest.raises(LicenseDenied) as ei:
        parse_local_pack_markdown(MISSING_LICENSE)
    assert "missing license" in str(ei.value).lower() or "missing" in str(ei.value).lower()


def test_reject_agpl():
    with pytest.raises(LicenseDenied) as ei:
        parse_local_pack_markdown(AGPL_SKILL)
    msg = str(ei.value).lower()
    assert "agpl" in msg or "disallowed" in msg


def test_pack_manifest_license_inherited():
    md = """---
kind: pack
license: Apache-2.0
---

---
id: from_pack
name: From pack
---

# Body
"""
    pack = parse_local_pack_markdown(md)
    assert len(pack["skills"]) == 1
    assert pack["skills"][0]["license"] == "Apache-2.0"
    assert pack["skills"][0]["slug"] == "from_pack"


def test_folder_like_files_pack():
    files = [
        {"name": "pack.yaml", "content": "license: BSD-3-Clause\nname: demo-pack\n"},
        {
            "name": "alpha/SKILL.md",
            "content": "---\nid: alpha\nname: Alpha\n---\n\n# Alpha\n",
        },
        {
            "name": "beta/SKILL.md",
            "content": "---\nid: beta\nname: Beta\nlicense: MIT\n---\n\n# Beta\n",
        },
    ]
    pack = parse_local_pack_files(files)
    assert len(pack["skills"]) == 2
    by_slug = {s["slug"]: s for s in pack["skills"]}
    assert by_slug["alpha"]["license"] == "BSD-3-Clause"
    assert by_slug["beta"]["license"] == "MIT"


def test_reject_gpl_and_proprietary():
    for bad in ("GPL-3.0", "Proprietary", "Commercial", "LGPL-3.0"):
        with pytest.raises(LicenseDenied):
            assert_allowed_license(bad)


def test_parse_skill_md_exposes_license():
    parsed = parse_skill_md(MIT_SKILL)
    assert parsed["license"] == "MIT"


def test_import_scope_user_default_firm_admin_only():
    from donna_api.routers.skills import _resolve_import_scope
    from fastapi import HTTPException

    def _actor(roles: list[str]):
        return SimpleNamespace(
            id="u1",
            org_id="o1",
            roles=roles,
            has=lambda role, _roles=roles: __import__(
                "donna_api.security", fromlist=["has_at_least"]
            ).has_at_least(_roles, role),
        )

    lawyer = _actor(["lawyer"])
    admin = _actor(["app_admin"])
    assert _resolve_import_scope(None, lawyer) == "user"
    assert _resolve_import_scope("user", lawyer) == "user"
    with pytest.raises(HTTPException) as ei:
        _resolve_import_scope("firm", lawyer)
    assert ei.value.status_code == 403
    assert _resolve_import_scope("firm", admin) == "firm"
