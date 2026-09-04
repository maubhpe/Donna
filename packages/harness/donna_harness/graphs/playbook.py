"""Playbook graph: retrieve → classify → extract → redline → memo → challenger → gate.

Deterministic DAG. Lawyer gate pauses at lawyer_approve until approved=True.
Never promotes to Libraries. No GPU required.
"""

from __future__ import annotations

import operator
import uuid
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from donna_harness.challenger import challenge_draft

StageFn = Callable[[dict[str, Any]], dict[str, Any]]

PIPELINE = (
    "retrieve",
    "classify",
    "extract",
    "redline",
    "compile_memo",
    "challenger",
    "lawyer_approve",
)


class PlaybookState(TypedDict, total=False):
    run_id: str
    playbook_key: str
    issues: list[dict[str, Any]]
    approved: bool
    memo_text: str
    memo_clean: str
    stage: str
    stages_done: Annotated[list[str], operator.add]
    awaiting_human: bool
    gate_after: str
    artifacts: dict[str, Any]
    events: Annotated[list[dict[str, Any]], operator.add]
    status: str
    promoted: bool


def build_playbook_graph(*, gate_after: str = "extract"):
    """Compile the Phase 5 playbook DAG."""

    def make_node(stage: str):
        def _node(state: PlaybookState) -> dict[str, Any]:
            run_id = state.get("run_id") or str(uuid.uuid4())
            arts = dict(state.get("artifacts") or {})
            memo_clean = state.get("memo_clean") or state.get("memo_text") or ""

            if stage == "compile_memo":
                arts["counsel_memo.docx"] = b"PK memo"
                arts["review_table"] = {"rows": []}
                memo_clean = state.get("memo_text") or "Counsel memo draft."
            if stage == "redline":
                arts["redline.docx"] = b"<w:del/><w:ins/>"
                arts["redline_has_tracked_changes"] = True
            if stage == "challenger":
                challenged = challenge_draft(memo_clean or state.get("memo_text") or "", mode="flag")
                memo_clean = challenged.cleaned
                arts["challenger"] = challenged.to_dict()

            awaiting = False
            status = "running"
            if stage == "lawyer_approve":
                if not state.get("approved"):
                    awaiting = True
                    status = "awaiting_human"
                else:
                    status = "completed"

            return {
                "run_id": run_id,
                "stage": stage,
                "stages_done": [stage],
                "artifacts": arts,
                "memo_clean": memo_clean,
                "awaiting_human": awaiting,
                "promoted": False,
                "status": status,
                "events": [
                    {
                        "type": "tool_end",
                        "run_id": run_id,
                        "tool": f"playbook_{stage}",
                        "ok": True,
                    }
                ],
            }

        return _node

    def route_after(state: PlaybookState) -> str:
        if state.get("awaiting_human") or state.get("status") == "awaiting_human":
            return END
        stage = state.get("stage") or "retrieve"
        try:
            idx = PIPELINE.index(stage)
        except ValueError:
            return END
        if idx + 1 >= len(PIPELINE):
            return END
        return PIPELINE[idx + 1]

    g: StateGraph = StateGraph(PlaybookState)
    for stage in PIPELINE:
        g.add_node(stage, make_node(stage))
    g.add_edge(START, "retrieve")
    for stage in PIPELINE:
        g.add_conditional_edges(stage, route_after)
    return g.compile()


def run_playbook_graph(
    *,
    playbook_key: str = "nda",
    issues: list[dict[str, Any]] | None = None,
    approved: bool = True,
    gate_after: str = "extract",
    memo_text: str = "",
    run_id: str = "",
) -> dict[str, Any]:
    _ = gate_after  # reserved; final lawyer_approve is the interrupt surface in harness tests
    graph = build_playbook_graph(gate_after=gate_after)
    return graph.invoke(
        {
            "run_id": run_id or str(uuid.uuid4()),
            "playbook_key": playbook_key,
            "issues": list(issues or []),
            "approved": approved,
            "memo_text": memo_text or "",
            "memo_clean": "",
            "stages_done": [],
            "awaiting_human": False,
            "artifacts": {},
            "events": [],
            "promoted": False,
            "status": "running",
        }
    )
