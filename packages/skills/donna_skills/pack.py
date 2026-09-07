"""Import and export SKILL.md packs. No network."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CLOSED_DEFAULTS = {"read_matter_files", "search_vault", "cite_sources", "write_deliverable"}
OFF_DEFAULTS = {"web_search", "fetch_url", "bash_sandbox"}


def parse_skill_md(raw: str) -> dict[str, Any]:
    text = raw or ""
    meta: dict[str, Any] = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            loaded = yaml.safe_load(parts[1]) or {}
            if isinstance(loaded, dict):
                meta = loaded
            body = parts[2].lstrip("\n")
    slug = str(meta.get("id") or meta.get("slug") or "").strip()
    name = str(meta.get("name") or slug or "Skill").strip()
    tools = meta.get("tools") or []
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.strip("[]").split(",") if t.strip()]
    enabled_default = bool(meta.get("enabled_default", slug in CLOSED_DEFAULTS))
    if slug in OFF_DEFAULTS:
        enabled_default = False
    scope_raw = str(meta.get("scope") or "").strip().lower()
    if scope_raw not in {"system", "user", "firm"}:
        if slug.startswith("firm-") or slug.startswith("firm_"):
            scope_raw = "firm"
        else:
            scope_raw = "system" if slug in CLOSED_DEFAULTS or slug in OFF_DEFAULTS else "user"
    return {
        "slug": slug,
        "name": name,
        "version": str(meta.get("version") or "1.0.0"),
        "enabled_default": enabled_default,
        "requires_egress": bool(meta.get("requires_egress")),
        "tools": [str(t) for t in tools],
        "body": body.strip() + "\n",
        "description": body.strip().split("\n", 1)[0][:400] if body.strip() else name,
        "closed": slug in CLOSED_DEFAULTS or not bool(meta.get("requires_egress")),
        "scope": scope_raw,
    }


def render_skill_md(row: dict[str, Any]) -> str:
    tools = row.get("tools") or []
    fm = {
        "id": row.get("slug") or "",
        "name": row.get("name") or "",
        "version": row.get("version") or "1.0.0",
        "enabled_default": bool(row.get("enabled")),
        "requires_egress": bool(row.get("requires_egress")),
        "tools": tools,
    }
    scope = str(row.get("scope") or "").strip().lower()
    if scope in {"system", "user", "firm"}:
        fm["scope"] = scope
    return "---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\n" + (row.get("body") or "").lstrip()


def load_disk_packs(skills_dir: str | Path) -> list[dict[str, Any]]:
    root = Path(skills_dir)
    if not root.is_dir():
        return []
    packs = []
    for skill_md in sorted(root.glob("*/SKILL.md")):
        packs.append(parse_skill_md(skill_md.read_text(encoding="utf-8")))
    return packs
