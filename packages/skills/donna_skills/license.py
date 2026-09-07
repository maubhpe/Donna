"""SPDX / license gate for local skill pack import. Fail closed. No network.

AussieAgentsSkills catalog import waits on SPDX clearance — not wired here.
Only local packs with an allowlisted license (front matter or pack manifest) may import.
"""

from __future__ import annotations

from typing import Any

# Canonical allowlist (SPDX ids). Close aliases normalize to these.
ALLOWED_SPDX = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
    }
)

# Explicit rejects (and close aliases) — never import.
_REJECT_EXPLICIT = frozenset(
    {
        "AGPL",
        "AGPL-3.0",
        "AGPL-3.0-ONLY",
        "AGPL-3.0-OR-LATER",
        "GPL",
        "GPL-2.0",
        "GPL-3.0",
        "GPL-2.0-ONLY",
        "GPL-3.0-ONLY",
        "GPL-2.0-OR-LATER",
        "GPL-3.0-OR-LATER",
        "LGPL",
        "LGPL-2.1",
        "LGPL-3.0",
        "PROPRIETARY",
        "COMMERCIAL",
        "UNLICENSED",
        "ALL-RIGHTS-RESERVED",
        "UNKNOWN",
        "NONE",
    }
)

_ALIASES: dict[str, str] = {
    "MIT": "MIT",
    "MIT-LICENSE": "MIT",
    "MIT LICENSE": "MIT",
    "X11": "MIT",
    "APACHE-2.0": "Apache-2.0",
    "APACHE 2.0": "Apache-2.0",
    "APACHE-2": "Apache-2.0",
    "APACHE2": "Apache-2.0",
    "APACHE LICENSE 2.0": "Apache-2.0",
    "APACHE LICENSE, VERSION 2.0": "Apache-2.0",
    "BSD-2-CLAUSE": "BSD-2-Clause",
    "BSD 2-CLAUSE": "BSD-2-Clause",
    "BSD-2": "BSD-2-Clause",
    "FREEBSD": "BSD-2-Clause",
    "SIMPLIFIED BSD": "BSD-2-Clause",
    "BSD-3-CLAUSE": "BSD-3-Clause",
    "BSD 3-CLAUSE": "BSD-3-Clause",
    "BSD-3": "BSD-3-Clause",
    "NEW BSD": "BSD-3-Clause",
    "REVISED BSD": "BSD-3-Clause",
}


class LicenseDenied(ValueError):
    """Raised when a pack/skill license is missing, unknown, or disallowed."""


def _clean(raw: Any) -> str:
    return " ".join(str(raw or "").strip().split())


def normalize_spdx(raw: Any) -> str | None:
    """Return canonical SPDX id if allowlisted (after alias), else None for empty."""
    text = _clean(raw)
    if not text:
        return None
    key = text.upper().replace("_", "-")
    # Also try spaced form for alias table
    spaced = text.upper()
    if key in _ALIASES:
        return _ALIASES[key]
    if spaced in _ALIASES:
        return _ALIASES[spaced]
    # Direct canonical match (case-insensitive)
    for allowed in ALLOWED_SPDX:
        if key == allowed.upper():
            return allowed
    return ""  # present but not allowlisted


def extract_license_field(meta: dict[str, Any] | None) -> Any:
    """Pull license/SPDX from front matter or pack manifest dict."""
    if not isinstance(meta, dict):
        return None
    for key in ("license", "spdx", "spdx_id", "spdx-id", "Licence", "License"):
        if key in meta and meta.get(key) not in (None, ""):
            return meta.get(key)
    return None


def assert_allowed_license(raw: Any, *, source: str = "skill") -> str:
    """Fail closed: require an allowlisted SPDX. Returns canonical id.

    Rejects missing, unknown, AGPL/GPL family, Proprietary, and anything else
    not on the local allowlist. Local-only — no remote license lookup.
    """
    text = _clean(raw)
    if not text:
        raise LicenseDenied(
            f"missing license/SPDX on {source}; allow only MIT, Apache-2.0, "
            "BSD-2-Clause, BSD-3-Clause (AussieAgentsSkills waits on SPDX — not imported here)"
        )
    key = text.upper().replace("_", "-")
    if key in _REJECT_EXPLICIT or key.startswith("AGPL") or key.startswith("GPL-") or key == "GPL":
        raise LicenseDenied(
            f"disallowed license {text!r} on {source}; AGPL/GPL/Proprietary rejected"
        )
    canonical = normalize_spdx(text)
    if not canonical:
        raise LicenseDenied(
            f"unknown or disallowed license {text!r} on {source}; "
            "allow only MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause"
        )
    return canonical
