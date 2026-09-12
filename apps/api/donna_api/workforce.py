"""Workforce mode: opt-in multi-specialist cowork for Legal Assistant.

Default remains **single-agent**. Workforce must be explicitly requested
(``workforce=true`` / UI toggle) — fail-closed, never silent enable.

Phase 3: journal still records one human job-title step per role and still
pauses on the Review gate. Retrieve+review run through the harness graph
(parallel) and the challenger drops unverified claims. Events are
worker_id / tool / status only — no prompts, no vault bytes.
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

WORKFORCE_ROLES: tuple[dict[str, Any], ...] = (
    {
        "label": "Coordinate",
        "detail": "Planner scopes the workforce job and assigns specialist roles.",
        "task_class": "coordinate",
        "worker_type": "legal_assistant",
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
        "parallel_group": "retrieve_review",
    },
    {
        "label": "Draft",
        "detail": "Draft a deliverable outline from specialist notes.",
        "task_class": "draft",
        "worker_type": "drafter",
        "gate": False,
    },
    {
        "label": "Review",
        "detail": "Review findings against matter documents before sensitive steps.",
        "task_class": "review",
        "worker_type": "reviewer",
        "gate": True,
        "parallel_group": "retrieve_review",
    },
    {
        "label": "Playbook",
        "detail": "Playbook wrap-up: package outcomes for the thread (no silent promote).",
        "task_class": "playbook",
        "worker_type": "legal_assistant",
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


def _safe_events(events: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in events or []:
        out.append(
            {
                "worker_id": str(raw.get("worker_id") or "")[:80],
                "worker_type": str(raw.get("worker_type") or "")[:80],
                "tool": str(raw.get("tool") or "")[:80],
                "status": str(raw.get("status") or "")[:40],
            }
        )
    return out


def _format_events(events: list[dict[str, str]]) -> str:
    lines = []
    for ev in events:
        wid = ev.get("worker_id") or ev.get("worker_type") or "worker"
        tool = ev.get("tool") or "tool"
        status = ev.get("status") or ""
        lines.append(f"{wid} · {tool} · {status}")
    return "\n".join(lines)


def run_workforce_pass(config: dict | None) -> dict[str, Any]:
    """Harness pass: parallel retrieve+review, challenger, merge. No vault bytes in events."""
    cfg = config or {}
    source = str(cfg.get("source_text") or "")
    query = str(cfg.get("query") or cfg.get("title") or "workforce")
    claims = list(cfg.get("claims") or [])
    try:
        from donna_harness.workforce_graph import run_workforce
    except Exception:
        return {"events": [], "survivors": [], "dropped": [], "merge": {}}
    result = run_workforce(
        query=query,
        source_text=source,
        extra_claims=claims,
        parallel=True,
    )
    result["events"] = _safe_events(list(result.get("events") or []))
    return result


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
    """Execute journal roles. Pause on mid-run gates. Attach harness events.

    Live Ollama quality is Test Pending / Not Performed. This path does not
    need an exact gpt-oss:20b string.
    """
    if not is_workforce_run(run):
        raise JournalError("not a workforce run", status_code=400)
    if run.status in {STATUS_CANCELLED, STATUS_FAILED}:
        raise JournalError(f"run is {run.status}", status_code=400)
    harness = run_workforce_pass(config)
    events = list(harness.get("events") or [])
    dropped_n = len(harness.get("dropped") or [])
    event_blob = _format_events(events)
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
        extra = ""
        if step.label in {"Research", "Review"}:
            extra = "Parallel group: retrieve+review."
        if step.label == "Review" and dropped_n:
            extra = f"{extra} Challenger dropped {dropped_n} unsupported claim(s).".strip()
        if step.label == "Playbook" and event_blob:
            extra = f"Merge\n{event_blob}"
        if not (step.detail or "").strip():
            step.detail = f"Workforce · Completed: {step.label}"
        elif "Outcome:" not in (step.detail or ""):
            step.detail = f"{step.detail.rstrip()}\n\nOutcome: {step.label} finished."
        if extra and extra not in (step.detail or ""):
            step.detail = f"{step.detail.rstrip()}\n\n{extra}"[:8000]
        step.status = STATUS_COMPLETED
        step.finished_at = _now()
        db.flush()
    run.status = STATUS_COMPLETED
    run.updated_at = _now()
    db.flush()
    return run
