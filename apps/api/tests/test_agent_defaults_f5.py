"""F5/DI1: default Legal Assistant / Legal Worker system instructions."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.agent_defaults import (  # noqa: E402
    LEGAL_ASSISTANT_INSTRUCTIONS,
    LEGAL_WORKER_INSTRUCTIONS,
    default_instructions_for,
    resolve_legal_assistant_instructions,
    resolve_legal_worker_instructions,
    should_replace_assistant_instructions,
    should_replace_worker_instructions,
)
from donna_harness.graphs import run_assistant_graph  # noqa: E402
from donna_harness.loop import LlmDecision, LoopState  # noqa: E402


def test_di1_default_strings() -> None:
    assert "Analyse the User question" in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "be concise in your first response" in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "The user talks only to you." in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "plan and coordinate specialist workers" in LEGAL_ASSISTANT_INSTRUCTIONS
    assert LEGAL_WORKER_INSTRUCTIONS == (
        "You are the Specialist worker. Use Tools and Skills to answer to the Chief of Staff. "
        "The Chief of Staff always talks to you."
    )


def test_default_instructions_for_roles() -> None:
    assert default_instructions_for(kind="chief_of_staff") == LEGAL_ASSISTANT_INSTRUCTIONS
    assert default_instructions_for(kind="worker", worker_type="legal_worker") == LEGAL_WORKER_INSTRUCTIONS
    assert default_instructions_for(kind="worker", worker_type="retriever") == ""


def test_resolve_prefers_agent_then_default() -> None:
    custom = SimpleNamespace(instructions="Custom CoS.")
    assert resolve_legal_assistant_instructions(custom) == "Custom CoS."
    assert resolve_legal_assistant_instructions(SimpleNamespace(instructions="")) == LEGAL_ASSISTANT_INSTRUCTIONS
    assert resolve_legal_worker_instructions(None) == LEGAL_WORKER_INSTRUCTIONS


def test_legacy_and_f5_assistant_seeds_are_replaceable() -> None:
    legacy = (
        "You are the Chief of Staff. Plan, coordinate specialist workers, and answer with citations "
        "when the vault is used. The user always talks to you."
    )
    f5 = (
        "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. "
        "The user always talks to you."
    )
    assert should_replace_assistant_instructions(legacy)
    assert should_replace_assistant_instructions(f5)
    assert should_replace_assistant_instructions("")
    assert not should_replace_assistant_instructions("Admin customized instructions.")
    assert not should_replace_assistant_instructions(LEGAL_ASSISTANT_INSTRUCTIONS)
    assert should_replace_worker_instructions("")
    assert not should_replace_worker_instructions("Keep me.")


def test_assistant_graph_uses_system_instructions() -> None:
    seen: list[str] = []

    def invoke_llm(messages, schemas):
        for m in messages:
            if m.get("role") == "system":
                seen.append(str(m.get("content") or ""))
        return LlmDecision(content="ok")

    def invoke_tool(name, **kwargs):
        raise AssertionError("no tools")

    out = run_assistant_graph(
        invoke_llm=invoke_llm,
        invoke_tool=invoke_tool,
        query="hello",
        state=LoopState(),
        enabled_slugs=set(),
        require_approve_writes=False,
        system_instructions=LEGAL_ASSISTANT_INSTRUCTIONS,
    )
    assert out.text == "ok"
    assert seen
    assert seen[0].startswith(LEGAL_ASSISTANT_INSTRUCTIONS)
    assert "Donna Counsel" not in seen[0]
    assert "closed sandbox tools" in seen[0]
