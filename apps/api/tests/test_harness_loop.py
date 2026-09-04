"""Phase 1: closed-tool ReAct loop is the production planner."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_harness.loop import LlmDecision, LoopState, resume_loop, run_tool_loop  # noqa: E402
from donna_harness.plan import plan_turn  # noqa: E402
from donna_harness.policy import ToolDenied, assert_closed_tool  # noqa: E402
from donna_harness import PRODUCTION_PLANNER  # noqa: E402

ALL_SKILLS = {"read_matter_files", "search_vault", "cite_sources", "write_deliverable"}


def test_production_planner_is_the_loop() -> None:
    assert PRODUCTION_PLANNER == "run_tool_loop"
    preview = plan_turn("what is the liability cap?", {"retriever", "reviewer"})
    assert preview.rationale.startswith("heuristic")
    # Keyword plan is preview-only. Runtime is run_tool_loop.


def test_forbidden_tools_denied() -> None:
    for name in ("web_search", "bash", "fetch_url", "mcp", "http", "graph", "bash_sandbox"):
        try:
            assert_closed_tool(name, ALL_SKILLS)
            raise AssertionError(f"{name} should be denied")
        except ToolDenied as exc:
            assert name in str(exc) or "off" in str(exc)


def test_forbidden_tools_never_execute() -> None:
    calls: list[str] = []

    def invoke_llm(messages, schemas):
        return LlmDecision(tool_calls=[{"name": "web_search", "arguments": {"query": "x"}}])

    def invoke_tool(name, **kwargs):
        calls.append(name)
        return {"ok": True}

    box = LoopState(messages=[{"role": "user", "content": "search the web"}])
    out = run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=box,
        enabled_slugs=ALL_SKILLS,
        max_steps=2,
    )
    assert calls == []
    assert any(e.get("type") == "tool_denied" and e.get("name") == "web_search" for e in out.events)


def test_multi_step_tool_loop_and_cite() -> None:
    step = {"n": 0}

    def invoke_llm(messages, schemas):
        step["n"] += 1
        if step["n"] == 1:
            return LlmDecision(
                tool_calls=[
                    {
                        "name": "vault_search",
                        "arguments": {"query": "liability cap"},
                    }
                ]
            )
        if step["n"] == 2:
            return LlmDecision(
                tool_calls=[
                    {
                        "name": "cite",
                        "arguments": {
                            "filename": "nda.pdf",
                            "locator": "p.3",
                            "quote": "Liability is capped at $100,000",
                            "file_id": "file-1",
                        },
                    }
                ]
            )
        return LlmDecision(content="The liability cap is $100,000 [1].")

    def invoke_tool(name, **kwargs):
        if name == "vault_search":
            return {
                "hits": [
                    {
                        "file_id": "file-1",
                        "filename": "nda.pdf",
                        "locator": "p.3",
                        "quote": "Liability is capped at $100,000",
                        "chunk_id": "chunk-1",
                    }
                ]
            }
        if name == "cite":
            return {
                "file_id": kwargs.get("file_id") or "file-1",
                "filename": kwargs.get("filename") or "nda.pdf",
                "locator": kwargs.get("locator") or "p.3",
                "quote": kwargs.get("quote") or "",
                "href": "/v1/files/file-1/span",
            }
        raise AssertionError(name)

    out = run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=LoopState(messages=[{"role": "user", "content": "what is the liability cap?"}]),
        enabled_slugs=ALL_SKILLS,
    )
    assert out.status == "completed"
    assert "100,000" in out.text
    assert out.citations
    assert any(c.get("file_id") == "file-1" for c in out.citations)
    assert step["n"] >= 3


def test_write_output_interrupts_until_approved() -> None:
    step = {"n": 0}
    wrote = {"n": 0}

    def invoke_llm(messages, schemas):
        step["n"] += 1
        if step["n"] == 1:
            return LlmDecision(
                tool_calls=[
                    {
                        "name": "write_output",
                        "arguments": {"filename": "memo.md", "content": "# Memo\nCap is $100k."},
                    }
                ]
            )
        return LlmDecision(content="Memo drafted.")

    def invoke_tool(name, **kwargs):
        wrote["n"] += 1
        return {"id": "out-1", "filename": kwargs.get("filename") or "memo.md"}

    first = run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=LoopState(messages=[{"role": "user", "content": "write a memo"}]),
        enabled_slugs=ALL_SKILLS,
        require_approve_writes=True,
    )
    assert first.status == "interrupted"
    assert first.pending_writes
    assert wrote["n"] == 0
    assert any(e.get("type") == "interrupt" for e in first.events)

    dumped = first.to_dict()
    restored = LoopState.from_dict(dumped)
    second = resume_loop(
        restored,
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        enabled_slugs=ALL_SKILLS,
        require_approve_writes=True,
    )
    assert wrote["n"] == 1
    assert second.artifacts
    assert second.artifacts[0]["filename"] == "memo.md"
    assert second.status in {"completed", "running"}
