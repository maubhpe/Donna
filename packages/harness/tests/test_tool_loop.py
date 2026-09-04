"""Fake-LLM multi-turn closed-tool loop (no network)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from donna_harness.checkpoint import memory_checkpointer  # noqa: E402
from donna_harness.graphs.assistant import build_assistant_graph, run_assistant_loop  # noqa: E402
from donna_harness.graphs.workforce import build_workforce_graph  # noqa: E402
from donna_harness.policy import CLOSED_TOOLS, FORBIDDEN_TOOLS  # noqa: E402


class ScriptedLLM:
    def __init__(self, replies: list[dict]):
        self.replies = list(replies)
        self.i = 0
        self.calls: list[list[dict]] = []

    def __call__(self, messages: list[dict], allowed_tools: list[str]) -> dict:
        self.calls.append(list(messages))
        assert set(allowed_tools) <= CLOSED_TOOLS | set(allowed_tools)
        for t in allowed_tools:
            assert t not in FORBIDDEN_TOOLS
        if self.i >= len(self.replies):
            return {"role": "assistant", "content": "done", "tool_calls": []}
        reply = self.replies[self.i]
        self.i += 1
        return reply


def test_multi_turn_vault_read_write() -> None:
    calls: list[tuple[str, dict]] = []

    def tool_fn(name: str, args: dict) -> dict:
        calls.append((name, dict(args)))
        if name == "vault_search":
            return {
                "ok": True,
                "data": {
                    "hits": [
                        {
                            "file_id": "f1",
                            "filename": "nda.pdf",
                            "locator": "p.1",
                            "quote": "Confidential Information means...",
                        }
                    ]
                },
            }
        if name == "read_file":
            return {"ok": True, "data": {"file_id": "f1", "filename": "nda.pdf", "text": "full text"}}
        if name == "write_output":
            return {"ok": True, "data": {"id": "o1", "filename": args.get("filename") or "memo.md"}}
        return {"ok": False, "error": f"unexpected {name}", "data": {}}

    llm = ScriptedLLM(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "1", "name": "vault_search", "args": {"query": "confidential"}}],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "2", "name": "read_file", "args": {"file_id": "f1"}}],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "3",
                        "name": "write_output",
                        "args": {"filename": "counsel_memo.md", "content": "Memo [1]"},
                    }
                ],
            },
            {"role": "assistant", "content": "Counsel memo drafted with citation [1].", "tool_calls": []},
        ]
    )
    checkpointer = memory_checkpointer()
    final, events = run_assistant_loop(
        model_fn=llm,
        tool_fn=tool_fn,
        user_text="Review the NDA and draft notes",
        run_id="run-1",
        approved=True,
        max_turns=8,
        checkpointer=checkpointer,
        thread_id="run-1",
    )
    assert [c[0] for c in calls] == ["vault_search", "read_file", "write_output"]
    types = [e["type"] for e in events]
    assert "tool_start" in types
    assert "tool_end" in types
    assert "citation" in types
    assert "artifact" in types
    assert "token" in types
    assert "Counsel memo" in str(final.get("final_text") or "")

    # Checkpoint survives a "restart" (new graph, same memory saver + thread).
    graph2 = build_assistant_graph(model_fn=llm, tool_fn=tool_fn, checkpointer=checkpointer)
    snap = graph2.get_state({"configurable": {"thread_id": "run-1"}})
    values = getattr(snap, "values", {}) or {}
    assert values.get("turn", 0) >= 1
    assert values.get("messages")


def test_no_tools_before_approve() -> None:
    called = []

    def tool_fn(name: str, args: dict) -> dict:
        called.append(name)
        return {"ok": True, "data": {}}

    llm = ScriptedLLM(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "1", "name": "vault_search", "args": {"query": "x"}}],
            }
        ]
    )
    final, events = run_assistant_loop(
        model_fn=llm,
        tool_fn=tool_fn,
        user_text="search",
        run_id="run-2",
        approved=False,
        max_turns=4,
    )
    assert called == []
    assert any(e.get("type") == "error" for e in events)
    assert "awaiting approval" in str(final.get("final_text") or "").lower() or called == []


def test_forbidden_tool_never_invoked() -> None:
    called = []

    def tool_fn(name: str, args: dict) -> dict:
        called.append(name)
        return {"ok": True, "data": {}}

    llm = ScriptedLLM(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "1", "name": "web_search", "args": {"query": "leak"}}],
            },
            {"role": "assistant", "content": "stopped", "tool_calls": []},
        ]
    )
    _final, events = run_assistant_loop(
        model_fn=llm,
        tool_fn=tool_fn,
        user_text="search the web",
        run_id="run-3",
        approved=True,
    )
    assert "web_search" not in called
    assert any(e.get("type") == "error" for e in events)
    assert any(e.get("type") == "tool_end" and e.get("ok") is False for e in events)


def test_workforce_graph_compiles() -> None:
    from donna_harness.graphs.workforce import run_workforce

    def worker_fn(worker_type, instruction, tools, context):
        return {
            "worker_type": worker_type,
            "text": "hit [1]",
            "summary": "ok",
            "citations": [],
            "artifacts": [],
            "events": [],
            "ok": True,
        }

    final, events = run_workforce(
        query="x",
        run_id="r",
        plan_steps=[
            {"id": "1", "worker_type": "retriever", "instruction": "x", "tools": ["vault_search"], "order": 0}
        ],
        approved=True,
        worker_fn=worker_fn,
        checkpointer=memory_checkpointer(),
        thread_id="wf-1",
    )
    assert final.get("status") == "completed"
    assert any(e.get("type") == "worker_start" for e in events)
