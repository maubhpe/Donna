"""SPDX / licence gate for local Skill import. Fail closed. No network.

Follows the Licences section of docs/internal/product-rules.md:

- MIT, BSD (any BSD-n-Clause), Apache-2.0 → allowed, no stop.
- AGPL (any variant) → always blocked; an Admin approval does not lift it.
- Needs the user's yes ("warn" class) → blocked until an Admin approves that Skill:
  GPL, MPL, EPL, SSPL-class (SSPL, BUSL/BSL, Elastic, Commons Clause), proprietary,
  unknown or missing SPDX, and LGPL that was modified or copied into the Skill.
- LGPL used unchanged as a separate dependency → allowed. The Skill (or its pack
  manifest) must say so with ``license_modified: false``; if that key is absent
  Donna cannot tell, so LGPL is treated as modified (warn).

Approval is per Skill (by Skill id/slug); see ``approved_skill_slugs`` callers in the
API (Administration settings key ``skills.licence_approvals`` or donna.yaml
``skills.licence_approvals``).
"""

from __future__ import annotations

import re
from typing import Any, Iterable

ALLOWED = "allowed"
WARN = "warn"
BLOCKED = "blocked"

# Canonical allowlist (SPDX ids). Close aliases normalize to these.
ALLOWED_SPDX = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "BSD-3-Clause-Clear",
        "BSD-4-Clause",
        "0BSD",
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
    "BSD-3-CLAUSE-CLEAR": "BSD-3-Clause-Clear",
    "BSD-4-CLAUSE": "BSD-4-Clause",
    "0BSD": "0BSD",
    "BSD": "BSD-3-Clause",
}

# Prefix families (upper-case, after "_"→"-").
_AGPL_PREFIXES = ("AGPL",)
_LGPL_PREFIXES = ("LGPL", "GNU LESSER")
_WARN_PREFIXES = (
    "GPL",
    "GNU GENERAL",
    "MPL",
    "MOZILLA",
    "EPL",
    "ECLIPSE",
    "SSPL",
    "SERVER SIDE PUBLIC",
    "BUSL",
    "BSL-1",  # Business Source License (not BSL-1.0 Boost — see below)
    "BUSINESS SOURCE",
    "ELASTIC",
    "COMMONS-CLAUSE",
    "COMMONS CLAUSE",
)
# Boost Software License is permissive but not on the product allowlist → unknown (warn).

_MODIFIED_KEYS = ("license_modified", "licence_modified", "license-modified", "licence-modified")


class LicenseDenied(ValueError):
    """Licence stops the import.

    ``str(exc)`` is the Admin-facing message (may name the licence).
    ``user_message`` is plain language for Users (no SPDX names).
    ``klass`` is ``blocked`` (AGPL, never approvable) or ``warn`` (needs Admin approval).
    """

    def __init__(
        self,
        message: str,
        *,
        klass: str = WARN,
        spdx: str = "",
        skill: str = "",
        user_message: str = "",
    ) -> None:
        super().__init__(message)
        self.klass = klass
        self.spdx = spdx
        self.skill = skill
        self.user_message = user_message or (
            "This Skill can't be added. Its terms of use aren't allowed in Donna."
            if klass == BLOCKED
            else "This Skill can't be added yet. Its terms of use need an Administrator's approval first."
        )


def _clean(raw: Any) -> str:
    return " ".join(str(raw or "").strip().split())


def normalize_spdx(raw: Any) -> str | None:
    """Return canonical SPDX id if allowlisted (after alias); "" if present but not; None if empty."""
    text = _clean(raw)
    if not text:
        return None
    key = text.upper().replace("_", "-")
    if key in _ALIASES:
        return _ALIASES[key]
    if text.upper() in _ALIASES:
        return _ALIASES[text.upper()]
    for allowed in ALLOWED_SPDX:
        if key == allowed.upper():
            return allowed
    return ""


def parse_modified_flag(meta: dict[str, Any] | None) -> bool | None:
    """Read ``license_modified`` (or ``licence_modified``) → True / False / None (not stated)."""
    if not isinstance(meta, dict):
        return None
    for key in _MODIFIED_KEYS:
        if key in meta:
            val = meta.get(key)
            if isinstance(val, bool):
                return val
            s = str(val or "").strip().lower()
            if s in {"false", "no", "0", "unchanged", "off"}:
                return False
            if s in {"true", "yes", "1", "modified", "on", "copied"}:
                return True
    return None


def _classify_one(term: str, modified: bool | None) -> tuple[str, str]:
    key = term.upper().replace("_", "-").strip("() ")
    if not key:
        return WARN, ""
    canonical = normalize_spdx(term.strip("() "))
    if canonical:
        return ALLOWED, canonical
    if key.startswith(_AGPL_PREFIXES) or "AFFERO" in key:
        return BLOCKED, term
    if key.startswith(_LGPL_PREFIXES):
        # Unchanged LGPL used as a separate dependency needs no stop.
        return (ALLOWED if modified is False else WARN), term
    if key.startswith("BSL-1.0") or key.startswith("BOOST"):
        return WARN, term  # not on the allowlist → unknown
    if key.startswith(_WARN_PREFIXES):
        return WARN, term
    return WARN, term  # unknown / proprietary / anything else


_RANK = {ALLOWED: 0, WARN: 1, BLOCKED: 2}


def classify_license(raw: Any, *, modified: bool | None = None) -> tuple[str, str]:
    """Return (class, label). Simple SPDX expressions: OR → most permissive, AND / WITH → strictest."""
    text = _clean(raw)
    if not text:
        return WARN, ""
    # "X WITH some-exception": an exception only adds permissions → judge X.
    text_eval = re.sub(r"\s+WITH\s+[^\s()]+", "", text, flags=re.I)
    if text_eval != text:
        klass, label = classify_license(text_eval, modified=modified)
        return klass, (label if klass == ALLOWED and label == text_eval else text)
    has_or = re.search(r"\s+OR\s+", text, re.I) is not None
    has_and = re.search(r"\s+(?:AND|WITH)\s+", text, re.I) is not None
    if has_or and not has_and:
        terms = [t.strip() for t in re.split(r"\s+OR\s+", text, flags=re.I) if t.strip()]
        return min((_classify_one(t.rstrip("+"), modified) for t in terms), key=lambda r: _RANK[r[0]])
    terms = [t.strip() for t in re.split(r"\s+(?:AND|WITH|OR)\s+", text, flags=re.I) if t.strip()]
    results = [_classify_one(t.rstrip("+"), modified) for t in terms] or [(WARN, text)]
    worst = max(results, key=lambda r: _RANK[r[0]])
    if worst[0] == ALLOWED and len(results) == 1:
        return ALLOWED, results[0][1]
    return worst[0], text


def extract_license_field(meta: dict[str, Any] | None) -> Any:
    """Pull license/SPDX from front matter or pack manifest dict."""
    if not isinstance(meta, dict):
        return None
    for key in ("license", "licence", "spdx", "spdx_id", "spdx-id", "Licence", "License"):
        if key in meta and meta.get(key) not in (None, ""):
            return meta.get(key)
    return None


def normalize_approvals(raw: Any) -> frozenset[str]:
    """Approval list from config or the Admin settings store (list, JSON list, or comma text)."""
    items: Iterable[Any]
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("["):
            import json

            try:
                loaded = json.loads(s)
            except json.JSONDecodeError:
                loaded = []
            items = loaded if isinstance(loaded, list) else []
        else:
            items = s.split(",")
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = raw
    else:
        return frozenset()
    return frozenset(str(x).strip().lower() for x in items if str(x or "").strip())


def assert_allowed_license(
    raw: Any,
    *,
    source: str = "skill",
    skill_slug: str = "",
    approved: bool = False,
    modified: bool | None = None,
) -> str:
    """Fail closed per product licence rules. Returns the licence label to store.

    ``approved`` = an Admin approved this Skill by id (lifts warn class, never AGPL).
    """
    text = _clean(raw)
    klass, label = classify_license(text, modified=modified)
    slug = (skill_slug or "").strip()
    who = f"Skill '{slug}'" if slug else source
    approve_hint = (
        f"To approve, an Admin adds '{slug or '<skill id>'}' to skills.licence_approvals "
        "(Administration settings or donna.yaml) and imports again."
    )
    if klass == ALLOWED:
        return label or text
    if klass == BLOCKED:
        raise LicenseDenied(
            f"{who} is licensed {text!r} (AGPL family). AGPL is always blocked in Donna; "
            "an approval does not apply.",
            klass=BLOCKED,
            spdx=text,
            skill=slug,
        )
    if approved:
        return label or text or "UNKNOWN"
    if not text:
        msg = (
            f"{who} is missing a licence (SPDX) in its front matter and pack manifest. "
            f"An unknown licence needs the user's yes before import. {approve_hint}"
        )
    elif text.upper().replace("_", "-").startswith(_LGPL_PREFIXES):
        msg = (
            f"{who} is licensed {text!r} and does not state license_modified: false. "
            "LGPL code that was changed or copied into a Skill needs the user's yes before import. "
            f"{approve_hint}"
        )
    else:
        msg = f"{who} is licensed {text!r}, which needs the user's yes before import. {approve_hint}"
    raise LicenseDenied(msg, klass=WARN, spdx=text, skill=slug)
