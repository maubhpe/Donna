# Restricted skills cannot be enabled or run.

from __future__ import annotations

from typing import Any

from donna_api.tools import ToolDenied, assert_tool_allowed

RESTRICTED_SLUGS = frozenset({
    "web_search", "fetch_url", "bash_sandbox",
    "http", "http_fetch", "generic_http", "graph", "mcp",
})

SKILL_TO_TOOLS = {
    "read_matter_files": ["read_file", "list_files"],
    "search_vault": ["vault_search"],
    "cite_sources": ["cite"],
    "write_deliverable": ["write_output"],
    "extract_clauses": ["extract_clauses"],
    "redline_docx": ["redline_docx"],
    "draft_counsel_memo": ["draft_counsel_memo"],
    "web_search": ["web_search"],
    "fetch_url": ["http_fetch", "fetch_url"],
    "bash_sandbox": ["bash", "bash_sandbox"],
}


class SkillDenied(RuntimeError):
    pass


def refuse_restricted_enable(slug: str) -> None:
    if str(slug or "") in RESTRICTED_SLUGS:
        raise SkillDenied("restricted skill cannot be enabled: %s" % slug)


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
