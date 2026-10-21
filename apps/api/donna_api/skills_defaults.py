"""Load seeded SKILL.md packs from disk for revert-to-default."""

from __future__ import annotations

from pathlib import Path
from typing import Any


_DEFAULT_TOOLS = "./packages/tools/donna_tools/packs"
# Firm Skills packs (firm-*). Moved from repo-root skills/ in 0.5.8 (REPO-TIDY).
DEFAULT_SKILLS = "./packages/skills/firm-skills"
# The old default as installs may still carry it: live donna.yaml copied from the example
# before 0.5.8 ("./skills"), the compose default PATHS__SKILLS (./skills, i.e. /app/skills
# in the containers), or the same written without "./".
_LEGACY_SKILLS = {"./skills", "skills", "/app/skills"}


def _resolve_root(raw: str) -> Path:
    root = Path(raw)
    if not root.is_absolute():
        root = Path.cwd() / root
    return root


def _conf(config: dict | None) -> dict:
    if config is not None:
        return config
    try:
        from donna_api.runtime import cfg

        return cfg()
    except Exception:
        return {}


def _configured_skills(conf: dict) -> str:
    return str((conf.get("paths") or {}).get("skills") or "").strip()


def is_legacy_skills_path(raw: str) -> bool:
    """True when raw is the pre-0.5.8 default Firm Skills path (repo-root skills/)."""
    raw = (raw or "").strip()
    if not raw:
        return False
    norm = raw.rstrip("/") or raw
    if norm in _LEGACY_SKILLS:
        return True
    # Same folder written out in full (native installs run from the repo root).
    try:
        return Path(norm).is_absolute() and Path(norm).resolve() == (Path.cwd() / "skills").resolve()
    except OSError:
        return False


def skills_root(config: dict | None = None) -> Path:
    """Disk root for Firm Skills packs (Administration → Skills).

    Unset, or still the old default (repo-root ``skills/``, from a live config or env written
    before 0.5.8), maps to ``packages/skills/firm-skills``. A custom path is used as given.
    """
    raw = _configured_skills(_conf(config))
    if not raw or is_legacy_skills_path(raw):
        raw = DEFAULT_SKILLS
    return _resolve_root(raw)


def legacy_skills_root(config: dict | None = None) -> Path | None:
    """The old repo-root skills/ folder, if the config still names it and it still holds packs.

    Kept as an extra (lower-priority) root so packs an Admin added there by hand before 0.5.8
    still load after the update; the shipped firm-* packs come from the new folder first.
    """
    raw = _configured_skills(_conf(config))
    if not is_legacy_skills_path(raw):
        return None
    old = _resolve_root(raw)
    try:
        if old.is_dir() and any(old.glob("*/SKILL.md")):
            return old
    except OSError:
        return None
    return None


def tools_root(config: dict | None = None) -> Path:
    """Disk root for System Tool packs (Administration → System Tools)."""
    conf = _conf(config)
    paths = conf.get("paths") or {}
    raw = str(paths.get("tools") or "").strip()
    if not raw:
        # Prefer package-shipped packs when config omits paths.tools.
        try:
            from donna_tools import packs_root

            return packs_root()
        except Exception:
            raw = _DEFAULT_TOOLS
    return _resolve_root(raw)


def pack_roots(config: dict | None = None) -> list[Path]:
    """Ordered roots: firm Skills first, then any pre-0.5.8 skills/ packs, then System Tools."""
    roots: list[Path] = []
    for root in (skills_root(config), legacy_skills_root(config), tools_root(config)):
        if root is not None and root not in roots:
            roots.append(root)
    return roots


def load_disk_pack(slug: str, config: dict | None = None) -> dict[str, Any] | None:
    slug = (slug or "").strip()
    if not slug:
        return None
    try:
        from donna_skills.loader import load_packs
    except ImportError:
        load_packs = None
    for root in pack_roots(config):
        if load_packs is not None:
            for pack in load_packs(root):
                if pack.get("slug") == slug:
                    return pack
        skill_md = root / slug / "SKILL.md"
        if skill_md.is_file():
            try:
                from donna_skills.pack import parse_skill_md

                return parse_skill_md(skill_md.read_text(encoding="utf-8"))
            except Exception:
                return None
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
