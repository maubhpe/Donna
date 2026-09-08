"""Default system instructions for Legal Assistant and Legal Worker.

Single source for seed, Admin Agents create, and runtime fallbacks.
Product UI names: Legal Assistant (kind=chief_of_staff) and Legal Worker
(kind=worker, worker_type=legal_worker). Instruction text still uses the
Chief of Staff / Specialist worker framing.
"""

from __future__ import annotations

from typing import Any

LEGAL_ASSISTANT_INSTRUCTIONS = (
    "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. "
    "The user always talks to you."
)

LEGAL_WORKER_INSTRUCTIONS = (
    "You are the Specialist worker. Use Tools and Skills to answer to the Chief of Staff. "
    "The Chief of Staff always talks to you."
)

# Prior seed default — safe to replace on re-seed when unchanged by an admin.
_LEGACY_LEGAL_ASSISTANT_INSTRUCTIONS = (
    "You are the Chief of Staff. Plan, coordinate specialist workers, and answer with citations "
    "when the vault is used. The user always talks to you."
)


def resolve_legal_assistant_instructions(agent: Any | None = None) -> str:
    text = ""
    if agent is not None:
        text = str(getattr(agent, "instructions", "") or "").strip()
    return text or LEGAL_ASSISTANT_INSTRUCTIONS


def resolve_legal_worker_instructions(agent: Any | None = None) -> str:
    text = ""
    if agent is not None:
        text = str(getattr(agent, "instructions", "") or "").strip()
    return text or LEGAL_WORKER_INSTRUCTIONS


def default_instructions_for(*, kind: str, worker_type: str = "") -> str:
    """Instructions to apply when create/seed leaves the field blank."""
    k = (kind or "").strip().lower()
    wt = (worker_type or "").strip().lower()
    if k == "chief_of_staff" or wt == "chief_of_staff":
        return LEGAL_ASSISTANT_INSTRUCTIONS
    if wt == "legal_worker":
        return LEGAL_WORKER_INSTRUCTIONS
    return ""


def should_replace_assistant_instructions(current: str) -> bool:
    """True when current is empty or the known pre-F5 seed default."""
    text = (current or "").strip()
    if not text:
        return True
    return text == _LEGACY_LEGAL_ASSISTANT_INSTRUCTIONS.strip()


def should_replace_worker_instructions(current: str) -> bool:
    """True when Legal Worker instructions are empty (never overwrite custom)."""
    return not (current or "").strip()
