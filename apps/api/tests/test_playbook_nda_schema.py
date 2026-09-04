"""tests/playbook/test_nda_schema.py — issues present, outputs listed (Phase 5)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "shared-py"))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.playbooks import get_playbook, load_playbooks  # noqa: E402


def test_nda_msa_dpa_schema() -> None:
    catalog = {p.key: p for p in load_playbooks()}
    for key in ("nda", "msa", "dpa"):
        assert key in catalog
        pb = catalog[key]
        assert pb.issues, f"{key} must define issues"
        for issue in pb.issues:
            assert issue.id
            assert issue.prompt
            assert issue.position
            assert issue.fallback
        assert pb.outputs
        assert "counsel_memo.docx" in pb.outputs
        assert "review_table" in pb.outputs
        assert isinstance(pb.redline, bool)
        # Must not be the old Research/Review/Draft task_class triad only
        labels = {s.label.lower() for s in pb.steps}
        assert labels != {"research", "review", "draft"}
        assert not all(s.task_class for s in pb.steps)


def test_nda_has_expected_issue_ids() -> None:
    nda = get_playbook("nda")
    assert nda is not None
    ids = {i.id for i in nda.issues}
    assert "definition_confidential_information" in ids
    assert "term" in ids
