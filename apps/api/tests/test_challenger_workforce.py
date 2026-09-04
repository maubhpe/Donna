"""Phase 3: challenger + parallel workforce events. No Ollama."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "packages" / "harness"))

from donna_harness.challenger import challenge_claims  # noqa: E402
from donna_harness.workforce_graph import run_workforce  # noqa: E402

SOURCE = (
    "This NDA is governed by the laws of New South Wales. "
    "The liability cap is $1,000,000 per claim. Confidentiality survives termination."
)
GOOD = {
    "id": "c1",
    "text": "Liability cap is one million per claim.",
    "quote": "The liability cap is $1,000,000 per claim.",
}
BAD = {
    "id": "c2",
    "text": "Cap is twenty million.",
    "quote": "The liability cap is $20,000,000 per claim.",
}


def test_challenger_drops_unsupported_claim() -> None:
    out = challenge_claims([GOOD, BAD], SOURCE)
    ids_ok = {c["id"] for c in out["survivors"]}
    ids_drop = {c["id"] for c in out["dropped"]}
    assert "c1" in ids_ok
    assert "c2" in ids_drop
    assert out["dropped"][0]["reason"] == "quote not in source"
    blob = str(out["events"])
    assert "worker_id" in blob
    assert "verify_span" in blob
    assert SOURCE not in blob  # no vault bytes in events


def test_workforce_parallel_two_specialists_and_merge() -> None:
    out = run_workforce(
        query="What is the liability cap?",
        source_text=SOURCE,
        extra_claims=[GOOD, BAD],
        parallel=True,
    )
    workers = {e["worker_id"] for e in out["events"]}
    assert "retriever" in workers
    assert "reviewer" in workers
    assert "challenger" in workers
    assert "counsel" in workers
    tools = {e["tool"] for e in out["events"]}
    assert "vault_search" in tools
    assert "merge" in tools
    assert any(e["status"] == "dropped" for e in out["events"])
    assert "c1" in {c["id"] for c in out["survivors"]}
    assert "c2" in {c["id"] for c in out["dropped"]}
    assert "$20,000,000" not in " ".join(out["merge"]["accepted"])
    for ev in out["events"]:
        assert set(ev) >= {"worker_id", "tool", "status"}
        assert "prompt" not in ev
        assert SOURCE not in str(ev)
