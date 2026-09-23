"""Phase 1: closed-tool ReAct loop is the production planner."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_harness.loop import (  # noqa: E402
    LlmDecision,
    LoopState,
    closed_tool_schemas,
    resume_loop,
    run_tool_loop,
)
from donna_harness.plan import assert_plan_tools_allowed, plan_turn  # noqa: E402
from donna_harness.policy import ToolDenied, assert_closed_tool, resolve_tool  # noqa: E402
from donna_harness import PRODUCTION_PLANNER  # noqa: E402

ALL_SKILLS = {"read_matter_files", "search_vault", "cite_sources", "write_deliverable"}


def test_production_planner_is_the_loop() -> None:
    assert PRODUCTION_PLANNER == "run_tool_loop"
    preview = plan_turn("what is the liability cap?", {"retriever", "reviewer"})
    assert preview.rationale.startswith("heuristic")
    # Keyword plan is preview-only. Runtime is run_tool_loop.


def test_forbidden_tools_denied() -> None:
    # Egress tools denied when skill Off; bash forever denied.
    for name in ("web_search", "fetch_url", "mcp", "http", "graph"):
        try:
            assert_closed_tool(name, ALL_SKILLS)
            raise AssertionError(f"{name} should be denied while Off")
        except ToolDenied as exc:
            assert name in str(exc) or "off" in str(exc).lower() or "Admin" in str(exc)
    for name in ("bash", "bash_sandbox"):
        try:
            assert_closed_tool(name, ALL_SKILLS | {"bash", "bash_sandbox"})
            raise AssertionError(f"{name} should be forever denied")
        except ToolDenied as exc:
            assert "bash" in str(exc).lower() or "forever" in str(exc).lower()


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


def test_skill_slug_aliases_resolve_and_run() -> None:
    """QUICK_ACTIONS skill names must be registered and callable in the tool loop."""
    step = {"n": 0}
    wrote: list[dict] = []

    def invoke_llm(messages, schemas):
        names = {((s.get("function") or {}).get("name") or s.get("name")) for s in schemas}
        assert "read_matter_files" in names
        assert "write_deliverable" in names
        assert "search_vault" in names
        assert "cite_sources" in names
        step["n"] += 1
        if step["n"] == 1:
            return LlmDecision(tool_calls=[{"name": "read_matter_files", "arguments": {}}])
        if step["n"] == 2:
            return LlmDecision(
                tool_calls=[
                    {
                        "name": "write_deliverable",
                        "arguments": {"filename": "memo.md", "content": "# Memo\nCap is $100k."},
                    }
                ]
            )
        return LlmDecision(content="Listed files and drafted memo.md.")

    def invoke_tool(name, **kwargs):
        # Loop canonicalizes before invoke.
        if name == "list_files":
            return {"files": [{"id": "f1", "filename": "nda.pdf"}]}
        if name == "write_output":
            wrote.append(kwargs)
            return {"id": "out-1", "filename": kwargs.get("filename") or "memo.md"}
        raise AssertionError(name)

    out = run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=LoopState(messages=[{"role": "user", "content": "Using read_matter_files then write_deliverable"}]),
        enabled_slugs=ALL_SKILLS,
    )
    assert out.status == "completed"
    assert wrote and wrote[0].get("content")
    assert any(e.get("name") == "list_files" for e in out.events)
    assert any(e.get("name") == "write_output" for e in out.events)
    assert resolve_tool("read_matter_files") == "list_files"
    assert resolve_tool("write_deliverable") == "write_output"
    assert assert_closed_tool("read_matter_files", ALL_SKILLS) == "list_files"
    assert assert_plan_tools_allowed(["write_deliverable", "read_matter_files"]) == [
        "write_output",
        "list_files",
    ]


def test_disabled_skill_omitted_from_schemas() -> None:
    schemas = closed_tool_schemas({"search_vault", "cite_sources"})
    names = {((s.get("function") or {}).get("name") or "") for s in schemas}
    assert "search_vault" in names
    assert "vault_search" in names
    assert "read_matter_files" not in names
    assert "write_deliverable" not in names
    assert "write_output" not in names


def test_tools_then_answer_appends_assistant_tool_calls() -> None:
    """Gemma-style turn1: tool_calls + empty content; turn2: prose answer.

    History must include an OpenAI-shaped assistant tool_calls message before
    any role:tool for that step, or turn-2 context is invalid and text stays empty.
    """
    import json

    step = {"n": 0}
    call_id = "call_vault_1"

    def invoke_llm(messages, schemas):
        step["n"] += 1
        if step["n"] == 1:
            return LlmDecision(
                content="",
                tool_calls=[
                    {
                        "id": call_id,
                        "name": "vault_search",
                        "arguments": {"query": "liability cap"},
                    }
                ],
            )
        # Turn 2 sees valid history ending in role:tool
        roles = [m.get("role") for m in messages]
        assert "tool" in roles
        # Assistant tool_calls must precede the first tool message for this step
        first_tool_idx = next(i for i, m in enumerate(messages) if m.get("role") == "tool")
        prior = messages[:first_tool_idx]
        assert any(
            m.get("role") == "assistant" and m.get("tool_calls") for m in prior
        ), "assistant tool_calls message missing before role:tool"
        return LlmDecision(content="The liability cap is $100,000 based on the vault.")

    def invoke_tool(name, **kwargs):
        assert name == "vault_search"
        return {
            "hits": [
                {
                    "file_id": "file-1",
                    "filename": "nda.pdf",
                    "locator": "p.3",
                    "quote": "Liability is capped at $100,000",
                }
            ]
        }

    out = run_tool_loop(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        state=LoopState(messages=[{"role": "user", "content": "what is the liability cap?"}]),
        enabled_slugs=ALL_SKILLS,
        max_steps=4,
    )
    assert out.status == "completed"
    assert "100,000" in out.text
    assert "liability cap is $100,000" in out.text

    # (a) assistant with tool_calls before any role:tool
    first_tool_idx = next(i for i, m in enumerate(out.messages) if m.get("role") == "tool")
    assistant_tc = None
    for m in out.messages[:first_tool_idx]:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            assistant_tc = m
    assert assistant_tc is not None
    # content may be None/empty for turn1
    assert assistant_tc.get("content") in (None, "")

    # OpenAI shape
    tc = assistant_tc["tool_calls"][0]
    assert tc["id"] == call_id
    assert tc["type"] == "function"
    assert tc["function"]["name"] == "vault_search"
    args = tc["function"]["arguments"]
    assert isinstance(args, str)
    assert json.loads(args).get("query") == "liability cap"

    # (b) tool message has matching tool_call_id
    tool_msg = out.messages[first_tool_idx]
    assert tool_msg["role"] == "tool"
    assert tool_msg.get("tool_call_id") == call_id

