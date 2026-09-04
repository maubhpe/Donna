"""Redline graph: source docx + edits → OOXML tracked-change artifact.

Thin LangGraph wrapper. Harness-only path embeds minimal w:del/w:ins markers so
unit tests need no GPU and no API package.
"""

from __future__ import annotations

import operator
import uuid
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

ApplyFn = Callable[[bytes, list[dict[str, Any]]], bytes]
HasTrackedFn = Callable[[bytes], bool]


class RedlineState(TypedDict, total=False):
    run_id: str
    source_docx: bytes
    edits: list[dict[str, Any]]
    title: str
    body: str
    redline_docx: bytes
    has_tracked_changes: bool
    tags: list[str]
    events: Annotated[list[dict[str, Any]], operator.add]
    status: str


def build_redline_graph(
    *,
    apply_fn: ApplyFn | None = None,
    has_tracked_fn: HasTrackedFn | None = None,
    build_fn: Callable[..., bytes] | None = None,
):
    def _apply(source: bytes, edits: list[dict[str, Any]], title: str, body: str) -> bytes:
        if apply_fn is not None and source:
            return apply_fn(source, edits)
        if build_fn is not None:
            return build_fn(title=title, body=body, edits=edits)
        finds = " ".join(str(e.get("find") or "") for e in edits)
        reps = " ".join(str(e.get("replace") or "") for e in edits)
        return (
            b"PK\x03\x04stub"
            + f"<w:del>{finds}</w:del><w:ins>{reps or 'x'}</w:ins>".encode("utf-8")
        )

    def _has_tracked(data: bytes) -> bool:
        if has_tracked_fn is not None:
            return has_tracked_fn(data)
        return b"<w:del" in data or b"<w:ins" in data

    def _tags(data: bytes) -> list[str]:
        tags: list[str] = []
        if b"<w:del" in data:
            tags.append("w:del")
        if b"<w:ins" in data:
            tags.append("w:ins")
        return tags

    def apply_node(state: RedlineState) -> dict[str, Any]:
        run_id = state.get("run_id") or str(uuid.uuid4())
        edits = list(state.get("edits") or [])
        source = state.get("source_docx") or b""
        title = state.get("title") or "Donna redline"
        body = state.get("body") or ""
        out = _apply(source, edits, title, body)
        tracked = _has_tracked(out)
        tags = _tags(out)
        return {
            "run_id": run_id,
            "redline_docx": out,
            "has_tracked_changes": tracked,
            "tags": tags,
            "status": "ok" if tracked or not edits else "missing_revisions",
            "events": [
                {
                    "type": "artifact",
                    "run_id": run_id,
                    "filename": "redline.docx",
                    "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "has_tracked_changes": tracked,
                }
            ],
        }

    g: StateGraph = StateGraph(RedlineState)
    g.add_node("apply", apply_node)
    g.add_edge(START, "apply")
    g.add_edge("apply", END)
    return g.compile()


def run_redline_graph(
    *,
    source_docx: bytes = b"",
    edits: list[dict[str, Any]] | None = None,
    title: str = "Donna redline",
    body: str = "",
    run_id: str = "",
    apply_fn: ApplyFn | None = None,
    has_tracked_fn: HasTrackedFn | None = None,
    build_fn: Callable[..., bytes] | None = None,
) -> dict[str, Any]:
    graph = build_redline_graph(
        apply_fn=apply_fn, has_tracked_fn=has_tracked_fn, build_fn=build_fn
    )
    return graph.invoke(
        {
            "run_id": run_id or str(uuid.uuid4()),
            "source_docx": source_docx or b"",
            "edits": list(edits or []),
            "title": title,
            "body": body,
            "events": [],
        }
    )


# Back-compat alias
run_redline = run_redline_graph
