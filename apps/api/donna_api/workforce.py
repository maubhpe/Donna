"""Workforce mode (cw-6): opt-in multi-specialist cowork for Legal Assistant.

Default remains **single-agent**. Workforce must be explicitly requested
(``workforce=true`` / UI toggle) — fail-closed, never silent enable.

Pattern (Eigent-inspired, Apache-friendly reimplementation — no AGPL, no
hard LangGraph/Eigent/CAMEL dependency): planner coordinates sequential
specialist **role stubs** (Ingest → Research → Draft → Review → Playbook).
Each role lands as a job-title journal step. Closed-tool sandbox only;
local-only; no cloud; no new egress; no silent library RAG; promote/export
remain human-gated mid-run (or via cw-5 promote).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from donna_api.journal import (
    STATUS_AWAITING_HUMAN,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_PLANNED,
    STATUS_RUNNING,
    JournalError,
    create_run,
)
from donna_api.models import JournalRun

# Human job titles (Creative UX) — not bot / agent names.
# Order: planner first, then specialist workers.
WORKFORCE_ROLES: tuple[dict[str, Any], ...] = (
    {
        "label": "Coordinate",
        "detail": "Planner scopes the workforce job and assigns specialist roles.",
        "task_class": "coordinate",
        "worker_type": "chief_of_staff",
        "gate": False,
    },
    {
        "label": "Ingest",
        "detail": "Ingest / structure matter vault context for downstream specialists.",
        "task_class": "ingest",
        "worker_type": "retriever",
        "gate": False,
    },
    {
        "label": "Research",
        "detail": "Research and cite matter vault passages (closed tools only).",
        "task_class": "research",
        "worker_type": "researcher",
        "gate": False,
    },
    {
        "label": "Draft",
        "detail": "Draft a deliverable outline from specialist notes.",
        "task_class": "draft",
        "worker_type": "drafter",
        "gate": False,
    },
    {
        "label": "Challenge",
        "detail": "Challenge draft claims: demand citations; flag or strip unverified sentences before counsel sees them.",
        "task_class": "challenge",
        "worker_type": "challenger",
        "gate": False,
    },
    {
        "label": "Review",
        "detail": "Review findings against matter documents before sensitive steps.",
        "task_class": "review",
        "worker_type": "reviewer",
        "gate": True,  # mid-run gate (promote/export-class sensitivity)
    },
    {
        "label": "Playbook",
        "detail": "Playbook wrap-up: package outcomes for the thread (no silent promote).",
        "task_class": "playbook",
        "worker_type": "chief_of_staff",
        "gate": False,
    },
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_workforce_enabled(flag: bool | None) -> bool:
    """Fail-closed: only an explicit True enables workforce."""
    return flag is True


def is_workforce_run(run: JournalRun) -> bool:
    return bool(getattr(run, "workforce_mode", False))


def workforce_steps_for_journal() -> list[dict]:
    """Map specialist roles to journal create_run step dicts (job titles + task_class)."""
    steps: list[dict] = []
    for i, role in enumerate(WORKFORCE_ROLES):
        detail = str(role.get("detail") or "")
        if role.get("gate"):
            note = "Requires approval before this step (promote/export-class gate)."
            detail = f"{detail.rstrip()}\n\n{note}".strip() if detail else note
        steps.append(
            {
                "order": i,
                "label": str(role["label"])[:200],
                "detail": detail[:8000],
                "status": STATUS_PLANNED,
                "task_class": str(role.get("task_class") or ""),
                "worker_type": str(role.get("worker_type") or ""),
                "gate": bool(role.get("gate")),
            }
        )
    return steps


def gate_ordinals_for_workforce() -> set[int]:
    return {i for i, role in enumerate(WORKFORCE_ROLES) if role.get("gate")}


def propose_workforce_run(
    db: Session,
    *,
    matter_id: str,
    org_id: str,
    created_by: str,
    conversation_id: str | None = None,
    title: str = "Workforce plan",
    model_name: str = "",
    config: dict | None = None,
    playbook_key: str | None = None,
) -> JournalRun:
    """Create a planned workforce journal run (does not execute). Opt-in only."""
    return create_run(
        db,
        matter_id=matter_id,
        org_id=org_id,
        created_by=created_by,
        title=(title or "Workforce plan")[:300],
        playbook_key=playbook_key,
        conversation_id=conversation_id,
        model_name=model_name,
        status=STATUS_PLANNED,
        config=config,
        workforce_mode=True,
        steps=workforce_steps_for_journal(),
    )


def execute_workforce_run(
    db: Session,
    run: JournalRun,
    *,
    config: dict | None = None,
) -> JournalRun:
    """Sequential specialist stubs (planner → roles). Pause on mid-run gates.

    True concurrent fan-out is deferred — journal still records one step per
    specialist role. Closed-tool / local stub outcomes only (no LLM egress).
    """
    _ = config  # reserved for future route tags / sandbox wiring
    if not is_workforce_run(run):
        raise JournalError("not a workforce run", status_code=400)
    if run.status in {STATUS_CANCELLED, STATUS_FAILED}:
        raise JournalError(f"run is {run.status}", status_code=400)
    gates = gate_ordinals_for_workforce()
    run.status = STATUS_RUNNING
    run.updated_at = _now()
    db.flush()
    steps = sorted(run.steps, key=lambda s: int(s.ordinal or 0))
    for step in steps:
        if step.status in {STATUS_COMPLETED, STATUS_CANCELLED, STATUS_FAILED}:
            continue
        ordinal = int(step.ordinal or 0)
        if ordinal in gates and step.status in {STATUS_PLANNED, STATUS_AWAITING_HUMAN}:
            step.status = STATUS_AWAITING_HUMAN
            run.status = STATUS_AWAITING_HUMAN
            run.updated_at = _now()
            if "Requires approval" not in (step.detail or ""):
                step.detail = (
                    f"{(step.detail or '').rstrip()}\n\n"
                    "Requires approval before this step (promote/export-class gate)."
                ).strip()
            db.flush()
            return run
        started = _now()
        step.status = STATUS_RUNNING
        step.started_at = step.started_at or started
        db.flush()
        # Local stub outcome — role title only; no prompts/secrets.
        if not (step.detail or "").strip():
            step.detail = f"Workforce · Completed: {step.label}"
        elif "Outcome:" not in (step.detail or ""):
            step.detail = f"{step.detail.rstrip()}\n\nOutcome: {step.label} finished."
        step.status = STATUS_COMPLETED
        step.finished_at = _now()
        db.flush()
    run.status = STATUS_COMPLETED
    run.updated_at = _now()
    db.flush()
    return run
