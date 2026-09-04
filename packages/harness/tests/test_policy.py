"""Closed/forbidden tool policy (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from donna_harness.policy import (  # noqa: E402
    CLOSED_TOOLS,
    DEFAULT_ENABLED_SKILL_SLUGS,
    FORBIDDEN_TOOLS,
    ToolDenied,
    assert_closed_tool,
)
from donna_harness.plan import assert_plan_tools_allowed, plan_for_assistant, plan_turn  # noqa: E402


def test_closed_tools_exclude_network() -> None:
    assert "bash" not in CLOSED_TOOLS
    assert "web_search" not in CLOSED_TOOLS
    assert "mcp" not in CLOSED_TOOLS
    assert "vault_search" in CLOSED_TOOLS
    assert "glob_files" in CLOSED_TOOLS


def test_forbidden_denied() -> None:
    for name in ("web_search", "fetch_url", "bash", "bash_sandbox", "mcp", "graph", "http"):
        assert name in FORBIDDEN_TOOLS
        with pytest.raises(ToolDenied):
            assert_closed_tool(name, DEFAULT_ENABLED_SKILL_SLUGS)


def test_unknown_tool_denied() -> None:
    with pytest.raises(ToolDenied):
        assert_closed_tool("explode_matter", DEFAULT_ENABLED_SKILL_SLUGS)


def test_plan_tools_never_add_forbidden() -> None:
    with pytest.raises(ToolDenied):
        assert_plan_tools_allowed(["vault_search", "web_search"])


def test_live_planner_shapes_review_draft_parallel() -> None:
    """Phase 3: review+draft plans put retriever+reviewer in the same parallel wave."""
    avail = {"retriever", "reviewer", "drafter", "researcher", "challenger"}
    live = plan_for_assistant("please review this NDA and draft a memo", avail)
    legacy = plan_turn("please review this NDA and draft a memo", avail)
    assert live.workers[0] == "retriever"
    assert "drafter" in live.workers
    assert "challenger" in live.workers
    by = {s.worker_type: s for s in live.steps}
    assert by["retriever"].order == by["reviewer"].order == 0
    assert by["drafter"].order == 1
    assert by["challenger"].order == 2
    assert "parallel" in live.rationale
    # Legacy still keyword-matches reviewer+drafter after retriever.
    assert "reviewer" in legacy.workers
    assert "drafter" in legacy.workers


def test_live_planner_default_without_review_draft_keywords() -> None:
    avail = {"retriever", "drafter", "challenger", "researcher"}
    live = plan_for_assistant("summarize the vault", avail)
    assert "default closed-tool" in live.rationale
    assert live.workers[0] == "retriever"
    assert "drafter" in live.workers
