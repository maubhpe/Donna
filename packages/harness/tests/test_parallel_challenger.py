"""Phase 3: parallel workers + challenger (no GPU / no network)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from donna_harness.challenger import challenge_draft  # noqa: E402
from donna_harness.graphs.workforce import (  # noqa: E402
    plan_steps_to_waves,
    run_workforce,
)
from donna_harness.plan import (  # noqa: E402
    Plan,
    PlanStep,
    plan_for_assistant,
    plan_review_and_draft,
)


def test_challenger_flags_unverified_sentence() -> None:
    draft = (
        "The governing law is Delaware [1]. "
        "The counterparty must destroy all copies within 30 days. "
        "Confidential Information is defined in section 1 [2]."
    )
    result = challenge_draft(draft, mode="flag")
    assert result.verified_count >= 2
    assert result.unverified_count >= 1
    assert any("destroy all copies" in s for s in result.flagged)
    assert "«UNVERIFIED:" in result.cleaned
    assert "[1]" in result.cleaned


def test_challenger_strips_unverified_sentence() -> None:
    draft = "Cited fact holds [1]. Unverified claim about damages. Another cite [2]."
    result = challenge_draft(draft, mode="strip")
    assert result.unverified_count >= 1
    assert any("damages" in s for s in result.stripped)
    assert "damages" not in result.cleaned
    assert "[1]" in result.cleaned


def test_review_draft_plan_parallel_retriever_reviewer() -> None:
    avail = {"retriever", "reviewer", "drafter", "challenger", "researcher"}
    plan = plan_review_and_draft(
        "Review this NDA and draft counsel notes",
        avail,
    )
    assert plan is not None
    by = {s.worker_type: s for s in plan.steps}
    assert "retriever" in by and "reviewer" in by
    assert by["retriever"].order == by["reviewer"].order == 0
    assert by["drafter"].order == 1
    assert by["challenger"].order == 2
    waves = plan_steps_to_waves(plan.steps)
    assert len(waves[0]) == 2
    assert {s["worker_type"] for s in waves[0]} == {"retriever", "reviewer"}
    assert waves[-1][0]["worker_type"] == "challenger"


def test_plan_for_assistant_includes_challenger() -> None:
    plan = plan_for_assistant(
        "Review this NDA and draft counsel notes",
        {"retriever", "reviewer", "drafter", "challenger"},
    )
    types = [s.worker_type for s in plan.steps]
    assert "challenger" in types
    assert types.index("challenger") > types.index("drafter")


def test_parallel_wave_runs_concurrently() -> None:
    started: dict[str, float] = {}
    finished: dict[str, float] = {}

    def worker_fn(worker_type, instruction, tools, context):
        started[worker_type] = time.time()
        time.sleep(0.15)
        finished[worker_type] = time.time()
        text = f"{worker_type} ok"
        if worker_type == "drafter":
            text = "The term is two years [1]. Extra unverified sentence about penalties."
        if worker_type == "challenger":
            from donna_harness.challenger import challenge_draft as cd

            draft = str(context.get("draft_text") or "")
            r = cd(draft, mode="flag")
            return {
                "worker_type": "challenger",
                "text": r.cleaned,
                "summary": "challenged",
                "citations": [],
                "artifacts": [],
                "events": [],
                "challenge": r.to_dict(),
                "ok": True,
            }
        return {
            "worker_type": worker_type,
            "text": text,
            "summary": worker_type,
            "citations": [{"filename": "nda.pdf", "locator": "p.1", "quote": "term"}]
            if worker_type == "retriever"
            else [],
            "artifacts": [],
            "events": [],
            "ok": True,
        }

    plan = Plan(
        workers=["retriever", "reviewer", "drafter", "challenger"],
        rationale="test",
        steps=[
            PlanStep("retriever", "find", ["vault_search"], 0),
            PlanStep("reviewer", "review", ["vault_search"], 0),
            PlanStep("drafter", "draft", ["write_output"], 1),
            PlanStep("challenger", "challenge", ["cite"], 2),
        ],
    )
    final, events = run_workforce(
        query="Review this NDA and draft counsel notes",
        run_id="run-p3",
        plan=plan,
        approved=True,
        worker_fn=worker_fn,
    )
    # Overlap: each slept 0.15s; if sequential, gap would be >= 0.15
    assert "retriever" in started and "reviewer" in started
    overlap = min(finished["retriever"], finished["reviewer"]) - max(
        started["retriever"], started["reviewer"]
    )
    assert overlap > 0.05, f"expected parallel overlap, got {overlap}"

    types = [e["type"] for e in events]
    assert "worker_start" in types
    assert "worker_end" in types
    assert "plan" in types
    starts = [e for e in events if e.get("type") == "worker_start"]
    assert {e["worker_type"] for e in starts} >= {"retriever", "reviewer", "drafter", "challenger"}
    assert "«UNVERIFIED:" in str(final.get("final_text") or final.get("challenged_text") or "")
    assert final.get("status") == "completed"


def test_merge_surfaces_conflict_not_last_write_wins() -> None:
    def worker_fn(worker_type, instruction, tools, context):
        # Two parallel reviewers with divergent text
        text = "alpha path" if context.get("step_id") == "a" else "beta path"
        return {
            "worker_type": "reviewer",
            "text": text,
            "summary": text,
            "citations": [],
            "artifacts": [],
            "events": [],
            "ok": True,
        }

    plan = Plan(
        workers=["reviewer"],
        rationale="conflict",
        steps=[
            PlanStep("reviewer", "a", [], 0),
            PlanStep("reviewer", "b", [], 0),
        ],
    )
    # Force distinct step ids
    plan.steps[0].order = 0
    steps = [
        {"id": "a", "worker_type": "reviewer", "instruction": "a", "tools": [], "order": 0},
        {"id": "b", "worker_type": "reviewer", "instruction": "b", "tools": [], "order": 0},
    ]
    final, events = run_workforce(
        query="x",
        run_id="run-conflict",
        plan_steps=steps,
        approved=True,
        worker_fn=worker_fn,
    )
    assert any(e.get("type") == "conflict" for e in events)
    assert final.get("conflicts")
    body = str(final.get("final_text") or "")
    assert "Conflicts for Chief of Staff" in body
    # Both candidates preserved in conflict payload (not overwritten)
    conflict = (final.get("conflicts") or [None])[0]
    assert conflict and len(conflict.get("candidates") or []) == 2


def test_no_workforce_before_approve() -> None:
    called = []

    def worker_fn(worker_type, instruction, tools, context):
        called.append(worker_type)
        return {
            "worker_type": worker_type,
            "text": "",
            "summary": "",
            "citations": [],
            "artifacts": [],
            "events": [],
            "ok": True,
        }

    final, events = run_workforce(
        query="x",
        run_id="run-hold",
        plan_steps=[
            {"id": "1", "worker_type": "retriever", "instruction": "x", "tools": [], "order": 0}
        ],
        approved=False,
        worker_fn=worker_fn,
    )
    assert called == []
    assert any(e.get("type") == "error" for e in events)
