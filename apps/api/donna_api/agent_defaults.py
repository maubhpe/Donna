"""Default system instructions for Legal Assistant and Specialist Worker.

Single source for seed, Settings create, and runtime fallbacks.
Product UI: Legal Assistant (kind=legal_assistant) and Specialist Worker
(kind=worker, worker_type=specialist_worker).
"""

from __future__ import annotations

from typing import Any

KIND_LEGAL_ASSISTANT = "legal_assistant"
KIND_WORKER = "worker"
WORKER_SPECIALIST = "specialist_worker"

# One-release read compat for pre-UC4 rows (migration rewrites on upgrade).
_LEGACY_KIND_COS = "chief_of_staff"
_LEGACY_WORKER_LEGAL = "legal_worker"

LEGAL_ASSISTANT_NAME = "Legal Assistant"
SPECIALIST_WORKER_NAME = "Specialist Worker"

LEGAL_ASSISTANT_INSTRUCTIONS = (
    "You are the Legal Assistant. Analyse the User question, use your skills and tools where needed, "
    "and provide a response according to the question asked by the User.\n"
    "Unless requested otherwise, be concise in your first response, and offer the User with the option "
    "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
    "Map natural-language outcomes to closed tools without requiring the exact tool name — for example, "
    "filling a Forms Library template (e.g. form_f8) with matter/client info means call produce_office "
    "(template_name or template_item_id); drafting Office files uses produce_office; vault search uses "
    "search_vault / vault_search; reading matter or Library files uses list_files / read_file.\n"
    "The user talks only to you.\n"
    "You can plan and coordinate specialist workers as required."
)

LEGAL_WORKER_INSTRUCTIONS = (
    "You are the Specialist Worker. Use Tools and Skills to answer to the Legal Assistant. "
    "Map natural-language assignments to closed tools (including produce_office for Office produce "
    "and Library Form-Template fill) without requiring exact tool names. "
    "The Legal Assistant always talks to you."
)

# Prior defaults — safe to replace on re-seed when unchanged by an admin.
_REPLACEABLE_ASSISTANT = frozenset(
    {
        # pre-F5
        (
            "You are the Chief of Staff. Plan, coordinate specialist workers, and answer with citations "
            "when the vault is used. The user always talks to you."
        ),
        # F5
        (
            "You are the Chief of Staff. Plan, coordinate specialist workers, and answer to the User. "
            "The user always talks to you."
        ),
        # DI1 (CoS wording)
        (
            "You are the Chief of Staff. Analyse the User question, use your skills and tools where needed, "
            "and provide a response according to the question asked by the User.\n"
            "Unless requested otherwise, be concise in your first response, and offer the User with the option "
            "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
            "The user talks only to you.\n"
            "You can plan and coordinate specialist workers as required."
        ),
        # UC4 / pre-TU2 Legal Assistant (no NL→tool line)
        (
            "You are the Legal Assistant. Analyse the User question, use your skills and tools where needed, "
            "and provide a response according to the question asked by the User.\n"
            "Unless requested otherwise, be concise in your first response, and offer the User with the option "
            "to request further information (for example: Citations leveraged, Tables, Templates, Further Documents, etc)\n"
            "The user talks only to you.\n"
            "You can plan and coordinate specialist workers as required."
        ),
    }
)

_REPLACEABLE_WORKER = frozenset(
    {
        (
            "You are the Specialist worker. Use Tools and Skills to answer to the Chief of Staff. "
            "The Chief of Staff always talks to you."
        ),
        (
            "You are the Specialist Worker. Use Tools and Skills to answer to the Legal Assistant. "
            "The Legal Assistant always talks to you."
        ),
    }
)


def is_legal_assistant_kind(kind: str | None) -> bool:
    k = (kind or "").strip()
    return k in (KIND_LEGAL_ASSISTANT, _LEGACY_KIND_COS)


def is_specialist_worker_row(*, kind: str = "", worker_type: str = "", name: str = "") -> bool:
    if is_legal_assistant_kind(kind):
        return False
    wt = (worker_type or "").strip()
    if wt in (WORKER_SPECIALIST, _LEGACY_WORKER_LEGAL):
        return True
    return (name or "").strip() in (SPECIALIST_WORKER_NAME, "Legal Worker")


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
    if is_legal_assistant_kind(kind) or (worker_type or "").strip() in (
        KIND_LEGAL_ASSISTANT,
        _LEGACY_KIND_COS,
    ):
        return LEGAL_ASSISTANT_INSTRUCTIONS
    if is_specialist_worker_row(kind=kind, worker_type=worker_type):
        return LEGAL_WORKER_INSTRUCTIONS
    return ""


def should_replace_assistant_instructions(current: str) -> bool:
    """True when current is empty or a known prior default (never overwrite custom)."""
    text = (current or "").strip()
    if not text:
        return True
    return text in _REPLACEABLE_ASSISTANT


def should_replace_worker_instructions(current: str) -> bool:
    """True when empty or a known prior Specialist default (never overwrite custom)."""
    text = (current or "").strip()
    if not text:
        return True
    return text in _REPLACEABLE_WORKER
