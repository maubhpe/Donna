"""OOXML redline tracked changes (Phase 5)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / 'packages' / 'harness'))
sys.path.insert(0, str(ROOT.parent.parent / 'packages' / 'shared-py'))

from donna_api.redline import (  # noqa: E402
    RedlineEdit,
    apply_redline_edits,
    build_minimal_docx,
    build_redline_docx,
    has_tracked_changes,
    list_tracked_change_tags,
)
from donna_harness.graphs.redline import run_redline_graph  # noqa: E402


def test_build_redline_docx_emits_del_ins() -> None:
    edits = [
        RedlineEdit(find="two years", replace="three years after disclosure", comment="term"),
    ]
    data = build_redline_docx(
        title="Redline",
        body="Obligations last two years from the date of disclosure.",
        edits=edits,
    )
    tags = list_tracked_change_tags(data)
    assert tags == ["w:del", "w:ins"] or set(tags) == {"w:del", "w:ins"}
    assert has_tracked_changes(data)


def test_apply_onto_source_docx() -> None:
    source = build_minimal_docx(title="MSA", body="Liability is uncapped for all claims.")
    out = apply_redline_edits(
        source,
        [RedlineEdit(find="Liability is uncapped for all claims.", replace="Liability is capped at 12 months' fees.")],
    )
    assert has_tracked_changes(out)


def test_redline_graph_harness() -> None:
    result = run_redline_graph(
        edits=[{"find": "old clause", "replace": "new clause", "comment": "x"}],
    )
    assert result.get("has_tracked_changes") is True
    assert "w:del" in (result.get("tags") or [])
