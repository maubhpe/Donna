"""UC4/DI1: default Legal Assistant / Specialist Worker system instructions."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent / "packages" / "harness"))

from donna_api.agent_defaults import (  # noqa: E402
    KIND_LEGAL_ASSISTANT,
    LEGAL_ASSISTANT_INSTRUCTIONS,
    LEGAL_WORKER_INSTRUCTIONS,
    WORKER_SPECIALIST,
    default_instructions_for,
    is_legal_assistant_kind,
    resolve_legal_assistant_instructions,
    resolve_legal_worker_instructions,
    should_replace_assistant_instructions,
    should_replace_worker_instructions,
)
from donna_harness.graphs import run_assistant_graph  # noqa: E402
from donna_harness.loop import LlmDecision, LoopState  # noqa: E402


def test_uc4_default_strings() -> None:
    assert LEGAL_ASSISTANT_INSTRUCTIONS.startswith("You are the Legal Assistant.")
    assert "Chief of Staff" not in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "Legal Worker" not in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "produce_office" in LEGAL_ASSISTANT_INSTRUCTIONS
    assert "form_f8" in LEGAL_ASSISTANT_INSTRUCTIONS
    assert LEGAL_WORKER_INSTRUCTIONS.startswith("You are the Specialist Worker.")
    assert "Chief of Staff" not in LEGAL_WORKER_INSTRUCTIONS
    assert "Legal Assistant" in LEGAL_WORKER_INSTRUCTIONS
    assert "produce_office" in LEGAL_WORKER_INSTRUCTIONS


def test_default_instructions_for_roles() -> None:
    assert default_instructions_for(kind=KIND_LEGAL_ASSISTANT) == LEGAL_ASSISTANT_INSTRUCTIONS
    assert default_instructions_for(kind="chief_of_staff") == LEGAL_ASSISTANT_INSTRUCTIONS
    assert (
        default_instructions_for(kind="worker", worker_type=WORKER_SPECIALIST) == LEGAL_WORKER_INSTRUCTIONS
    )
    assert default_instructions_for(kind="worker", worker_type="legal_worker") == LEGAL_WORKER_INSTRUCTIONS
    assert default_instructions_for(kind="worker", worker_type="retriever") == ""
    assert is_legal_assistant_kind("legal_assistant")
    assert is_legal_assistant_kind("chief_of_staff")


def test_resolve_prefers_agent_then_default() -> None:
    custom = SimpleNamespace(instructions="Custom LA.")
    assert resolve_legal_assistant_instructions(custom) == "Custom LA."
    assert resolve_legal_assistant_instructions(SimpleNamespace(instructions="")) == LEGAL_ASSISTANT_INSTRUCTIONS
    assert resolve_legal_worker_instructions(None) == LEGAL_WORKER_INSTRUCTIONS


def test_prior_defaults_are_replaceable() -> None:
    di1 = (
        "You are the Chief of Staff. Analyse the User question, use your skills and tools where needed, "
        "and provide a response according to the question asked by the User.\n"
        "Unless requested otherwise, be concise in your first response, and offer the User with the option "
        "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
        "The user talks only to you.\n"
        "You can plan and coordinate specialist workers as required."
    )
    f5 = (
        "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. "
        "The user always talks to you."
    )
    pre_tu2 = (
        "You are the Legal Assistant. Analyse the User question, use your skills and tools where needed, "
        "and provide a response according to the question asked by the User.\n"
        "Unless requested otherwise, be concise in your first response, and offer the User with the option "
        "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
        "The user talks only to you.\n"
        "You can plan and coordinate specialist workers as required."
    )
    old_worker = (
        "You are the Specialist worker. Use Tools and Skills to answer to the Chief of Staff. "
        "The Chief of Staff always talks to you."
    )
    pre_tu2_worker = (
        "You are the Specialist Worker. Use Tools and Skills to answer to the Legal Assistant. "
        "The Legal Assistant always talks to you."
    )
    assert should_replace_assistant_instructions(di1)
    assert should_replace_assistant_instructions(f5)
    assert should_replace_assistant_instructions(pre_tu2)
    assert should_replace_assistant_instructions("")
    assert not should_replace_assistant_instructions("Admin customized instructions.")
    assert not should_replace_assistant_instructions(LEGAL_ASSISTANT_INSTRUCTIONS)
    assert should_replace_worker_instructions("")
    assert should_replace_worker_instructions(old_worker)
    assert should_replace_worker_instructions(pre_tu2_worker)
    assert not should_replace_worker_instructions("Keep me.")
    assert not should_replace_worker_instructions(LEGAL_WORKER_INSTRUCTIONS)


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
    assert "produce_office" in seen[0]
