"""TC1: System Tools catalog is Tools-first (1:1 tool→skill + legacy back-compat)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_harness.loop import closed_tool_schemas, closed_tools_catalog  # noqa: E402
from donna_harness.policy import (  # noqa: E402
    ADMIN_GATED_TOOLS,
    CLOSED_TOOLS,
    LEGACY_SKILLS_FOR_TOOL,
    SKILL_FOR_TOOL,
    assert_closed_tool,
    aliases_for_tool,
    catalog_tools,
)


def test_skill_for_tool_is_one_to_one() -> None:
    assert set(SKILL_FOR_TOOL) == catalog_tools()
    for tool, slug in SKILL_FOR_TOOL.items():
        assert tool == slug


def test_closed_tools_catalog_tools_first() -> None:
    rows = closed_tools_catalog()
    names = [r["name"] for r in rows]
    assert names[:13] == [
        "vault_search",
        "read_file",
        "list_files",
        "grep_files",
        "write_output",
        "edit_output",
        "cite",
        "produce_office",
        "inspect_pdf_form",
        "fill_pdf_form",
        "ocr_document",
        "render_pdf_page",
        "run_sidecar",
    ]
    assert set(names) == catalog_tools()
    assert ADMIN_GATED_TOOLS <= set(names)
    by_name = {r["name"]: r for r in rows}
    assert by_name["vault_search"]["skill"] == "vault_search"
    assert "search_vault" in by_name["vault_search"]["aliases"]
    assert "write_deliverable" in by_name["write_output"]["aliases"]
    assert "fill_form" in by_name["produce_office"]["aliases"]
    assert aliases_for_tool("cite") == ["cite_sources"]


def test_legacy_packs_still_enable_tools() -> None:
    legacy = {"read_matter_files", "search_vault", "cite_sources", "write_deliverable"}
    assert assert_closed_tool("read_file", legacy) == "read_file"
    assert assert_closed_tool("list_files", legacy) == "list_files"
    assert assert_closed_tool("vault_search", legacy) == "vault_search"
    assert assert_closed_tool("grep_files", legacy) == "grep_files"
    assert assert_closed_tool("cite", legacy) == "cite"
    assert assert_closed_tool("write_output", legacy) == "write_output"
    assert assert_closed_tool("edit_output", legacy) == "edit_output"
    assert assert_closed_tool("produce_office", legacy) == "produce_office"
    assert assert_closed_tool("fill_form", legacy) == "produce_office"


def test_one_to_one_skill_enables_without_legacy() -> None:
    assert assert_closed_tool("vault_search", {"vault_search"}) == "vault_search"
    assert assert_closed_tool("grep_files", {"grep_files"}) == "grep_files"
    assert assert_closed_tool("read_file", {"read_file"}) == "read_file"
    names = {s["function"]["name"] for s in closed_tool_schemas({"vault_search"})}
    assert "vault_search" in names
    assert "search_vault" in names
    assert "grep_files" not in names


_OWN_SLUG_ONLY = {
    "produce_office",
    "inspect_pdf_form",
    "fill_pdf_form",
    "ocr_document",
    "render_pdf_page",
    "run_sidecar",
}


def test_legacy_map_covers_closed_tools() -> None:
    for tool in CLOSED_TOOLS:
        if tool in _OWN_SLUG_ONLY:
            continue
        # Newer 1:1 tools rely on own slug only; original eight keep legacy packs.
        assert tool in LEGACY_SKILLS_FOR_TOOL


def test_new_tool_skill_packs_on_disk() -> None:
    root = Path(__file__).resolve().parents[3] / "packages" / "tools" / "donna_tools" / "packs"
    for slug in (
        "vault_search",
        "read_file",
        "list_files",
        "grep_files",
        "write_output",
        "edit_output",
        "cite",
        "produce_office",
        "inspect_pdf_form",
        "fill_pdf_form",
        "ocr_document",
        "render_pdf_page",
        "run_sidecar",
    ):
        path = root / slug / "SKILL.md"
        assert path.is_file(), path
        text = path.read_text(encoding="utf-8")
        assert slug in text
