# Restricted skills cannot be enabled or run.

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from donna_api.tools import ToolDenied, assert_tool_allowed

# Forever-restricted: Admin cannot enable (TC2 keeps bash closed).
RESTRICTED_SLUGS = frozenset({
    "bash_sandbox",
    "bash",
})

# Admin-gated egress skill slugs (System Tools On + endpoint).
EGRESS_SKILL_SLUGS = frozenset({
    "web_search",
    "fetch_url",
    "http",
    "http_fetch",
    "generic_http",
    "graph",
    "mcp",
})

SKILL_TO_TOOLS = {
    # TC1 1:1 tool skills
    "vault_search": ["vault_search"],
    "read_file": ["read_file"],
    "list_files": ["list_files"],
    "grep_files": ["grep_files"],
    "write_output": ["write_output"],
    "edit_output": ["edit_output"],
    "cite": ["cite"],
    "produce_office": ["produce_office"],
    "inspect_pdf_form": ["inspect_pdf_form"],
    "fill_pdf_form": ["fill_pdf_form"],
    "ocr_document": ["ocr_document"],
    "render_pdf_page": ["render_pdf_page"],
    "run_sidecar": ["run_sidecar"],
    # Legacy packs (back-compat)
    "read_matter_files": ["read_file", "list_files"],
    "search_vault": ["vault_search", "grep_files"],
    "cite_sources": ["cite"],
    "write_deliverable": ["write_output", "edit_output", "produce_office"],
    # TC2 admin-gated egress
    "web_search": ["web_search"],
    "fetch_url": ["fetch_url", "http_fetch"],
    "http": ["http"],
    "graph": ["graph"],
    "mcp": ["mcp"],
    "bash_sandbox": ["bash", "bash_sandbox"],
}

# Cap injected firm/user skill text so Counsel context stays bounded.
_MAX_SKILL_INJECT = 6000


class SkillDenied(RuntimeError):
    pass


def refuse_restricted_enable(slug: str) -> None:
    if str(slug or "") in RESTRICTED_SLUGS:
        raise SkillDenied("restricted skill cannot be enabled: %s" % slug)


def is_egress_skill(slug: str) -> bool:
    return str(slug or "") in EGRESS_SKILL_SLUGS


def _scope_of_skill(skill: Any) -> str:
    raw = str(getattr(skill, "scope", "") or "").strip().lower()
    if raw in {"system", "user", "firm"}:
        return raw
    if bool(getattr(skill, "builtin", False)):
        return "system"
    return "user"


def assert_skill_runnable(skill: Any, actor: Any, config: dict) -> str:
    if skill is None:
        raise SkillDenied("skill not found")
    slug = str(skill.slug or "")
    if not skill.enabled:
        raise SkillDenied("skill disabled: %s" % slug)
    if slug in RESTRICTED_SLUGS:
        raise SkillDenied("restricted skill cannot enable or run: %s" % slug)
    tools = SKILL_TO_TOOLS.get(slug) or []
    for tool in tools:
        try:
            assert_tool_allowed(tool)
        except ToolDenied as exc:
            raise SkillDenied(str(exc)) from exc
    return slug


def instruction_skills_for_la(db: Session, *, actor_id: str = "") -> list[Any]:
    """Enabled firm (+ actor user) skills whose contracts inject into Legal Assistant context.

    System/builtin closed tools are advertised via tool schemas / enabled_slugs — not here.
    Disabled firm skills are omitted (fail closed for LA use).
    """
    from donna_api.models import Skill

    rows = (
        db.query(Skill)
        .filter(Skill.enabled.is_(True))
        .order_by(Skill.name.asc())
        .all()
    )
    out: list[Any] = []
    for s in rows:
        if bool(getattr(s, "builtin", False)):
            continue
        scope = _scope_of_skill(s)
        if scope == "firm":
            out.append(s)
        elif scope == "user":
            owner = getattr(s, "owner_user_id", None)
            if owner is None or (actor_id and owner == actor_id):
                out.append(s)
    return out


def format_skills_for_la(skills: list[Any], *, budget: int = _MAX_SKILL_INJECT) -> str:
    """Render enabled instruction skills for Counsel matter context."""
    if not skills:
        return ""
    lines = ["Enabled skills (follow when relevant; closed-tool only — no web/HTTP/MCP):"]
    remaining = max(200, int(budget))
    for s in skills:
        name = (getattr(s, "name", None) or getattr(s, "slug", "") or "skill").strip()
        scope = _scope_of_skill(s)
        body = (getattr(s, "body", None) or getattr(s, "description", None) or "").strip()
        # Drop YAML front matter so the model sees instructions only.
        if body.startswith("---"):
            parts = body.split("---", 2)
            if len(parts) >= 3:
                body = parts[2].lstrip("\n")
        body = body.strip() or "(no contract text)"
        chunk = f"[{scope}] {name}:\n{body}"
        if len(chunk) > remaining:
            chunk = chunk[: max(0, remaining - 1)].rstrip() + "…"
        lines.append(chunk)
        remaining -= len(chunk) + 1
        if remaining <= 0:
            break
    return "\n\n".join(lines)


def skills_context_for_la(db: Session, *, actor_id: str = "") -> str:
    """Shortcut: enabled firm/user skill contracts for a Legal Assistant run."""
    return format_skills_for_la(instruction_skills_for_la(db, actor_id=actor_id))


def render_skill_md(skill: Any) -> str:
    enabled = "true" if skill.enabled else "false"
    req = "true" if getattr(skill, "requires_egress", False) else "false"
    tools = SKILL_TO_TOOLS.get(skill.slug, [])
    tool_list = ", ".join(tools)
    body = (getattr(skill, "body", "") or "").strip()
    if not body:
        body = ("# %s\n\n%s" % (skill.name, skill.description or "")).strip()
    if body.startswith("---"):
        return body + ("\n" if not body.endswith("\n") else "")
    return (
        "---\n"
        "id: %s\n"
        "name: %s\n"
        "version: 1.0.0\n"
        "enabled_default: %s\n"
        "requires_egress: %s\n"
        "tools: [%s]\n"
        "---\n\n"
        "%s\n" % (skill.slug, skill.name, enabled, req, tool_list, body)
    )
