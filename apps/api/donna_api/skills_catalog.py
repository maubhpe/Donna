"""SKILL.md front matter helper used by the skills router."""

from __future__ import annotations

from typing import Any


def _parse_front_matter(markdown: str) -> dict[str, Any]:
    try:
        from donna_skills.pack import parse_skill_md
    except ImportError:
        parse_skill_md = None
    if parse_skill_md is not None:
        parsed = parse_skill_md(markdown)
        return {
            "id": parsed.get("slug") or "",
            "name": parsed.get("name") or "",
            "enabled_default": bool(parsed.get("enabled_default")),
            "requires_egress": bool(parsed.get("requires_egress")),
            "body": parsed.get("body") or "",
            "tools": parsed.get("tools") or [],
            "scope": parsed.get("scope") or "",
            "license": parsed.get("license"),
        }
    text = markdown or ""
    meta: dict[str, Any] = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                import yaml

                loaded = yaml.safe_load(parts[1]) or {}
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception:
                meta = {}
            body = parts[2].lstrip("\n")
    license_raw = None
    for key in ("license", "spdx", "spdx_id", "spdx-id"):
        if key in meta and meta.get(key) not in (None, ""):
            license_raw = meta.get(key)
            break
    return {
        "id": str(meta.get("id") or meta.get("slug") or "").strip(),
        "name": str(meta.get("name") or "").strip(),
        "enabled_default": bool(meta.get("enabled_default", False)),
        "requires_egress": bool(meta.get("requires_egress")),
        "body": body,
        "tools": meta.get("tools") or [],
        "scope": str(meta.get("scope") or "").strip(),
        "license": license_raw,
    }
