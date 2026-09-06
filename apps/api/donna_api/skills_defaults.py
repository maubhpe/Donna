"""Load seeded SKILL.md packs from disk for revert-to-default."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def skills_root(config: dict | None = None) -> Path:
    if config is None:
        try:
            from donna_api.runtime import cfg

            conf = cfg()
        except Exception:
            conf = {}
    else:
        conf = config
    raw = str((conf.get("paths") or {}).get("skills") or "./skills")
    root = Path(raw)
    if not root.is_absolute():
        root = Path.cwd() / root
    return root


def load_disk_pack(slug: str, config: dict | None = None) -> dict[str, Any] | None:
    slug = (slug or "").strip()
    if not slug:
        return None
    try:
        from donna_skills.loader import load_packs
    except ImportError:
        load_packs = None
    root = skills_root(config)
    if load_packs is not None:
        for pack in load_packs(root):
            if pack.get("slug") == slug:
                return pack
    skill_md = root / slug / "SKILL.md"
    if not skill_md.is_file():
        return None
    try:
        from donna_skills.pack import parse_skill_md

        return parse_skill_md(skill_md.read_text(encoding="utf-8"))
    except Exception:
        return None


def default_body_markdown(pack: dict[str, Any]) -> str:
    """Full SKILL.md text suitable for storing in Skill.body."""
    try:
        from donna_skills.pack import render_skill_md

        return render_skill_md(
            {
                "slug": pack.get("slug") or "",
                "name": pack.get("name") or "",
                "version": pack.get("version") or "1.0.0",
                "enabled": bool(pack.get("enabled_default")),
                "requires_egress": bool(pack.get("requires_egress")),
                "tools": pack.get("tools") or [],
                "body": pack.get("body") or "",
            }
        )
    except Exception:
        body = (pack.get("body") or "").strip()
        return body + ("\n" if body and not body.endswith("\n") else "")
