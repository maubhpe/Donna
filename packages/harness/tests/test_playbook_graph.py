"""Playbook + redline graph smoke tests (no GPU)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from donna_harness.graphs.playbook import PIPELINE, run_playbook_graph  # noqa: E402
from donna_harness.graphs.redline import run_redline_graph  # noqa: E402
from donna_harness.policy import CLOSED_TOOLS  # noqa: E402


def test_playbook_graph_runs_all_stages() -> None:
    result = run_playbook_graph(
        playbook_key="nda",
        memo_text="The term is three years after disclosure [1].",
        approved=False,
    )
    assert result.get("stages_done") == list(PIPELINE)
    assert result.get("awaiting_human") is True
    assert result.get("memo_clean")


def test_playbook_graph_approved_clears_gate() -> None:
    result = run_playbook_graph(playbook_key="nda", approved=True, memo_text="Ok [1].")
    assert result.get("awaiting_human") is False


def test_phase5_tools_closed() -> None:
    for name in ("extract_clauses", "redline_docx", "draft_counsel_memo"):
        assert name in CLOSED_TOOLS


def test_redline_graph_tags() -> None:
    out = run_redline_graph(edits=[{"find": "a", "replace": "b"}])
    assert out["has_tracked_changes"] is True
