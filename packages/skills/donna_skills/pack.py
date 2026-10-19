"""Import and export SKILL.md packs. No network.

Local pack format (N3):
  - folder of SKILL.md files (optional pack.yaml / pack.yml / manifest.yaml with license), or
  - multi-file markdown pack (concatenated SKILL.md documents and/or a leading pack manifest).

Licence / SPDX comes from each skill or the pack manifest; see donna_skills.license for the rule.
AussieAgentsSkills catalog import waits on SPDX clearance — not pasted or fetched here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from donna_skills.license import (
    LicenseDenied,
    assert_allowed_license,
    extract_license_field,
    is_approved,
    parse_modified_flag,
)

CLOSED_DEFAULTS = {"read_matter_files", "search_vault", "cite_sources", "write_deliverable", "produce_office"}
OFF_DEFAULTS = {"web_search", "fetch_url", "bash_sandbox", "graph", "mcp", "http"}

_PACK_MANIFEST_NAMES = frozenset(
    {
        "pack.yaml",
        "pack.yml",
        "manifest.yaml",
        "manifest.yml",
        "PACK.md",
        "pack.md",
    }
)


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
    license_raw = extract_license_field(meta)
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
        "license": license_raw,
        "raw_markdown": text if text.startswith("---") else None,
        "meta": meta,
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
    lic = row.get("license")
    if lic:
        fm["license"] = lic
    return "---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\n" + (row.get("body") or "").lstrip()


def load_disk_packs(skills_dir: str | Path) -> list[dict[str, Any]]:
    root = Path(skills_dir)
    if not root.is_dir():
        return []
    packs = []
    for skill_md in sorted(root.glob("*/SKILL.md")):
        packs.append(parse_skill_md(skill_md.read_text(encoding="utf-8")))
    return packs


def _is_pack_manifest_meta(meta: dict[str, Any]) -> bool:
    """True when front matter describes a pack (not a single skill)."""
    if not isinstance(meta, dict):
        return False
    kind = str(meta.get("kind") or meta.get("type") or "").strip().lower()
    if kind in {"pack", "skill-pack", "skill_pack", "manifest"}:
        return True
    # Manifest-shaped: has license (or name) but no skill id/slug.
    has_id = bool(str(meta.get("id") or meta.get("slug") or "").strip())
    if has_id:
        return False
    return extract_license_field(meta) is not None or "skills" in meta


def parse_pack_manifest(raw: str) -> dict[str, Any]:
    """Parse pack.yaml / YAML front matter / bare YAML manifest."""
    text = (raw or "").strip()
    meta: dict[str, Any] = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            loaded = yaml.safe_load(parts[1]) or {}
            if isinstance(loaded, dict):
                meta = loaded
        else:
            loaded = yaml.safe_load(text) or {}
            if isinstance(loaded, dict):
                meta = loaded
    else:
        loaded = yaml.safe_load(text) or {}
        if isinstance(loaded, dict):
            meta = loaded
    return meta if isinstance(meta, dict) else {}


def split_skill_documents(markdown: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Split multi-document markdown into optional pack manifest + skill SKILL.md texts.

    Documents are separated by a line that is exactly `---` starting a new YAML
    front-matter block after a previous closed front matter. A leading pack
    manifest (no skill id) supplies a default license for members.
    """
    text = markdown or ""
    if not text.strip():
        return None, []

    if text.lstrip().startswith("---"):
        lines = text.splitlines(keepends=True)
        offsets: list[int] = []
        pos = 0
        for line in lines:
            if line.rstrip("\r\n") == "---":
                offsets.append(pos)
            pos += len(line)
        # Each document: front-matter open+close (two ---) then body until next open ---.
        docs: list[str] = []
        i = 0
        while i < len(offsets):
            open_at = offsets[i]
            if i + 1 >= len(offsets):
                break
            if i + 2 < len(offsets):
                end_at = offsets[i + 2]
                next_i = i + 2
            else:
                end_at = len(text)
                next_i = len(offsets)
            docs.append(text[open_at:end_at].strip() + "\n")
            i = next_i
        if not docs:
            docs = [text]
    else:
        docs = [text]

    pack_meta: dict[str, Any] | None = None
    skills: list[str] = []
    for doc in docs:
        if not doc.strip():
            continue
        parsed = parse_skill_md(doc)
        meta = parsed.get("meta") or {}
        if _is_pack_manifest_meta(meta) and not parsed.get("slug"):
            # Prefer YAML-only parse for manifests
            pack_meta = parse_pack_manifest(doc)
            continue
        # Non-front-matter YAML-only pack manifest (no ---)
        if not doc.lstrip().startswith("---"):
            try:
                loaded = yaml.safe_load(doc)
            except Exception:
                loaded = None
            if isinstance(loaded, dict) and _is_pack_manifest_meta(loaded):
                pack_meta = loaded
                continue
        skills.append(doc if doc.lstrip().startswith("---") else doc)
    return pack_meta, skills


def apply_pack_license(skill: dict[str, Any], pack_meta: dict[str, Any] | None) -> dict[str, Any]:
    """Inherit pack manifest license when skill omits one. Does not validate yet."""
    out = dict(skill)
    if out.get("license") in (None, ""):
        inherited = extract_license_field(pack_meta or {})
        if inherited not in (None, ""):
            out["license"] = inherited
    return out


def validate_import_license(
    skill: dict[str, Any],
    pack_meta: dict[str, Any] | None = None,
    approvals: frozenset[str] | set[str] | None = None,
) -> str:
    """Apply the product licence rule to a Skill (licence from Skill or pack manifest).

    ``approvals`` = normalised approval keys ``<skill id>|<licence>|<true|false|unset>``
    (see ``license.normalize_approvals``); lifts the warn class, never AGPL.
    LGPL passes only when the Skill or pack manifest says ``license_modified: false``.
    """
    merged = apply_pack_license(skill, pack_meta)
    slug = str(merged.get("slug") or "").strip()
    source = f"skill {slug or merged.get('name') or '(unnamed)'}"
    modified = parse_modified_flag(merged.get("meta") or {})
    if modified is None:
        modified = parse_modified_flag(pack_meta or {})
    approved = is_approved(approvals, slug, merged.get("license"), modified)
    return assert_allowed_license(
        merged.get("license"),
        source=source,
        skill_slug=slug,
        approved=approved,
        modified=modified,
    )


def parse_local_pack_markdown(markdown: str, approvals: frozenset[str] | None = None) -> dict[str, Any]:
    """Parse a single- or multi-skill markdown pack (local only).

    Returns {pack_meta, skills: [parsed skill dicts with license resolved]}.
    Raises LicenseDenied if any member's licence is blocked or awaits Admin approval.
    """
    pack_meta, raw_docs = split_skill_documents(markdown)
    if not raw_docs:
        # Manifest-only is not importable content
        raise LicenseDenied("pack contains no SKILL.md documents")
    skills: list[dict[str, Any]] = []
    for doc in raw_docs:
        parsed = parse_skill_md(doc)
        merged = apply_pack_license(parsed, pack_meta)
        lic = validate_import_license(merged, pack_meta, approvals)
        merged["license"] = lic
        # Preserve original markdown for storage when it had front matter
        if merged.get("raw_markdown"):
            merged["import_markdown"] = merged["raw_markdown"]
        else:
            merged["import_markdown"] = render_skill_md(
                {
                    **merged,
                    "enabled": merged.get("enabled_default"),
                }
            )
        skills.append(merged)
    return {"pack_meta": pack_meta or {}, "skills": skills}


def load_local_pack_folder(root: str | Path, approvals: frozenset[str] | None = None) -> dict[str, Any]:
    """Load a local folder pack: */SKILL.md plus optional pack manifest. No network."""
    base = Path(root)
    if not base.is_dir():
        raise FileNotFoundError(f"pack folder not found: {base}")
    pack_meta: dict[str, Any] | None = None
    for name in sorted(_PACK_MANIFEST_NAMES):
        path = base / name
        if path.is_file():
            pack_meta = parse_pack_manifest(path.read_text(encoding="utf-8"))
            break
    # Also allow pack.yaml at root already handled; nested not supported (thin).
    skill_docs: list[str] = []
    for skill_md in sorted(base.glob("*/SKILL.md")):
        skill_docs.append(skill_md.read_text(encoding="utf-8"))
    # Flat SKILL.md in root
    root_skill = base / "SKILL.md"
    if root_skill.is_file():
        skill_docs.insert(0, root_skill.read_text(encoding="utf-8"))
    if not skill_docs:
        raise LicenseDenied("pack folder contains no SKILL.md files")
    # Reuse markdown path with synthesized multi-doc by validating each
    skills: list[dict[str, Any]] = []
    for doc in skill_docs:
        parsed = parse_skill_md(doc)
        merged = apply_pack_license(parsed, pack_meta)
        lic = validate_import_license(merged, pack_meta, approvals)
        merged["license"] = lic
        merged["import_markdown"] = doc if doc.lstrip().startswith("---") else render_skill_md(
            {**merged, "enabled": merged.get("enabled_default")}
        )
        skills.append(merged)
    return {"pack_meta": pack_meta or {}, "skills": skills}


def parse_local_pack_files(
    files: list[dict[str, str]], approvals: frozenset[str] | None = None
) -> dict[str, Any]:
    """Parse an uploaded folder-like file list: [{name|path, content}, ...]. Local only.

    Recognizes pack.yaml / manifest and any path ending in SKILL.md.
    """
    pack_meta: dict[str, Any] | None = None
    skill_docs: list[str] = []
    for entry in files or []:
        name = str(entry.get("name") or entry.get("path") or "").strip().replace("\\", "/")
        content = entry.get("content") or ""
        base = Path(name).name
        lower = name.lower()
        if base.lower() in {n.lower() for n in _PACK_MANIFEST_NAMES} or base.lower() in {
            "pack.yaml",
            "pack.yml",
            "manifest.yaml",
            "manifest.yml",
        }:
            pack_meta = parse_pack_manifest(content)
            continue
        if lower.endswith("skill.md") or base.upper() == "SKILL.MD":
            skill_docs.append(content)
    if not skill_docs and len(files or []) == 1:
        # Single pasted/uploaded markdown treated as pack markdown
        return parse_local_pack_markdown((files or [])[0].get("content") or "", approvals)
    if not skill_docs:
        raise LicenseDenied("pack contains no SKILL.md files")
    skills: list[dict[str, Any]] = []
    for doc in skill_docs:
        parsed = parse_skill_md(doc)
        merged = apply_pack_license(parsed, pack_meta)
        lic = validate_import_license(merged, pack_meta, approvals)
        merged["license"] = lic
        merged["import_markdown"] = doc if doc.lstrip().startswith("---") else render_skill_md(
            {**merged, "enabled": merged.get("enabled_default")}
        )
        skills.append(merged)
    return {"pack_meta": pack_meta or {}, "skills": skills}
