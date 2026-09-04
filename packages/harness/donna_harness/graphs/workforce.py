"""Workforce graph skeleton (phase 1). Full parallel workers land in phase 3."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class WorkforceState(TypedDict, total=False):
    query: str
    run_id: str
    workers: list[str]
    status: str
    notes: list[str]


def build_workforce_graph(checkpointer: Any = None) -> Any:
    """Compile a minimal workforce skeleton that records intent and ends.

    Phase 1 only needs the graph registered; CoS assistant loop is the live path.
    """

    def propose(state: WorkforceState) -> dict[str, Any]:
        workers = list(state.get("workers") or [])
        return {
            "status": "skeleton",
            "notes": [
                "workforce skeleton: parallel specialists land in phase 3",
                f"requested workers: {', '.join(workers) or 'none'}",
            ],
        }

    g = StateGraph(WorkforceState)
    g.add_node("propose", propose)
    g.add_edge(START, "propose")
    g.add_edge("propose", END)
    return g.compile(checkpointer=checkpointer)
