"""Fresh-boot guard: alembic_version.version_num is varchar(32)."""

from __future__ import annotations

import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_REV = re.compile(r'^revision\s*=\s*["\']([^"\']+)["\']', re.M)


def test_alembic_revision_ids_fit_version_num_varchar32() -> None:
    assert VERSIONS.is_dir(), VERSIONS
    seen: dict[str, str] = {}
    for path in sorted(VERSIONS.glob("*.py")):
        if path.name.startswith("_"):
            continue
        text = path.read_text(encoding="utf-8")
        match = _REV.search(text)
        assert match, f"missing revision= in {path.name}"
        rev = match.group(1)
        assert len(rev) <= 32, (
            f"{path.name}: revision id {rev!r} is {len(rev)} chars; "
            "alembic_version.version_num is varchar(32) — fresh migrate aborts"
        )
        assert rev not in seen, f"duplicate revision id {rev!r}"
        seen[rev] = path.name
    assert "0012_am4_drop_prov_flags" in seen
    assert "0013_ch2_history_titles" in seen
    assert "0012_am4_drop_provider_role_flags" not in seen
