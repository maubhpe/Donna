"""Run journal: auditable plan → approve → execute steps for Legal Assistant / playbooks."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from donna_api.models import JournalRun, JournalStep

# Product vocabulary (cw-1). Distinct from AgentRun awaiting_approval where noted.
STATUS_PLANNED = "planned"
STATUS_APPROVED = "approved"
STATUS_RUNNING = "running"
STATUS_AWAITING_HUMAN = "awaiting_human"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

RUN_STATUSES = frozenset(
    {
        STATUS_PLANNED,
        STATUS_APPROVED,
        STATUS_RUNNING,
        STATUS_AWAITING_HUMAN,
        STATUS_COMPLETED,
        STATUS_FAILED,
        STATUS_CANCELLED,
    }
)

STEP_STATUSES = frozenset(
    {
        STATUS_PLANNED,
        STATUS_APPROVED,
        STATUS_RUNNING,
        STATUS_AWAITING_HUMAN,
        STATUS_COMPLETED,
        STATUS_FAILED,
        STATUS_CANCELLED,
    }
)

_APPROVABLE = frozenset({STATUS_PLANNED, STATUS_AWAITING_HUMAN})
_CANCELABLE = frozenset(
    {STATUS_PLANNED, STATUS_APPROVED, STATUS_RUNNING, STATUS_AWAITING_HUMAN}
)
_TERMINAL = frozenset({STATUS_COMPLETED, STATUS_FAILED, STATUS_CANCELLED})

# Human job titles (Creative UX) — not bot names.
WORKER_LABELS = {
    "retriever": "Retrieve sources",
    "reviewer": "Review",
    "drafter": "Draft",
    "researcher": "Research",
    "chief_of_staff": "Coordinate",
}

DEMO_STEPS = (
    {"label": "Research", "detail": "Gather matter vault context for the request."},
    {"label": "Review", "detail": "Check findings against the matter documents."},
    {"label": "Draft", "detail": "Prepare a deliverable outline for approval."},
)


class JournalError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def label_for_worker(worker_type: str) -> str:
    key = (worker_type or "").strip().lower()
    if key in WORKER_LABELS:
        return WORKER_LABELS[key]
    return (worker_type or "Step").replace("_", " ").strip().title() or "Step"


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def step_out(step: JournalStep) -> dict:
    return {
        "id": step.id,
        "order": int(step.ordinal or 0),
        "label": step.label or "",
        "status": step.status,
        "detail": step.detail or "",
        "started_at": _iso(step.started_at),
        "finished_at": _iso(step.finished_at),
    }


def run_out(run: JournalRun, steps: list[JournalStep] | None = None) -> dict:
    rows = steps if steps is not None else list(run.steps or [])
    rows = sorted(rows, key=lambda s: int(s.ordinal or 0))
    return {
        "id": run.id,
        "matter_id": run.matter_id,
        "conversation_id": run.conversation_id,
        "status": run.status,
        "title": run.title or "",
        "playbook_key": run.playbook_key,
        "created_by": run.created_by or "",
        "model_name": run.model_name or "",
        "agent_run_id": run.agent_run_id,
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
        "steps": [step_out(s) for s in rows],
    }


def create_run(
    db: Session,
    *,
    matter_id: str,
    org_id: str,
    created_by: str,
    title: str = "",
    playbook_key: str | None = None,
    conversation_id: str | None = None,
    agent_run_id: str | None = None,
    model_name: str = "",
    status: str = STATUS_PLANNED,
    steps: list[dict] | None = None,
) -> JournalRun:
    if status not in RUN_STATUSES:
        raise JournalError(f"invalid run status: {status}", status_code=400)
    run = JournalRun(
        matter_id=matter_id,
        conversation_id=conversation_id,
        org_id=org_id,
        status=status,
        title=(title or "")[:300],
        playbook_key=(playbook_key or None),
        created_by=created_by or "",
        agent_run_id=agent_run_id,
        model_name=(model_name or "")[:200],
        updated_at=_now(),
    )
    db.add(run)
    db.flush()
    for i, raw in enumerate(steps or []):
        row = raw or {}
        label = str(row.get("label") or "").strip()
        if not label:
            raise JournalError("step label required", status_code=400)
        step_status = str(row.get("status") or STATUS_PLANNED)
        if step_status not in STEP_STATUSES:
            raise JournalError(f"invalid step status: {step_status}", status_code=400)
        ordinal = int(row.get("order") if row.get("order") is not None else i)
        step = JournalStep(
            run_id=run.id,
            ordinal=ordinal,
            label=label[:200],
            status=step_status,
            detail=str(row.get("detail") or "")[:8000],
        )
        db.add(step)
    db.flush()
    db.refresh(run)
    return run


def propose_demo_run(
    db: Session,
    *,
    matter_id: str,
    org_id: str,
    created_by: str,
    conversation_id: str | None = None,
    title: str = "Proposed plan",
    playbook_key: str | None = None,
) -> JournalRun:
    """Stub plan for LA “Propose plan” when full orchestrate wiring is not used."""
    return create_run(
        db,
        matter_id=matter_id,
        org_id=org_id,
        created_by=created_by,
        title=title,
        playbook_key=playbook_key,
        conversation_id=conversation_id,
        status=STATUS_PLANNED,
        steps=[{"label": s["label"], "detail": s["detail"], "order": i} for i, s in enumerate(DEMO_STEPS)],
    )


def mirror_agent_plan(
    db: Session,
    *,
    matter_id: str,
    org_id: str,
    created_by: str,
    conversation_id: str | None,
    agent_run_id: str,
    query: str = "",
    plan_steps: list[dict],
    model_name: str = "",
    title: str = "",
) -> JournalRun:
    """Mirror an AgentRun(kind=plan) into the journal with human step labels.

    Audit rows store ids + job titles only — no prompt/instruction text.
    """
    steps = []
    for i, item in enumerate(plan_steps or []):
        worker = str(item.get("worker_type") or item.get("worker") or "")
        label = str(item.get("label") or "").strip() or label_for_worker(worker)
        steps.append(
            {
                "order": int(item.get("order") if item.get("order") is not None else i),
                "label": label,
                "detail": "",
                "status": STATUS_PLANNED,
            }
        )
    if not steps:
        steps = [{"order": 0, "label": "Coordinate", "detail": "", "status": STATUS_PLANNED}]
    # Title is a short UI label (not the full prompt). Prefer explicit title.
    safe_title = (title or "").strip()
    if not safe_title:
        safe_title = "Plan"
    return create_run(
        db,
        matter_id=matter_id,
        org_id=org_id,
        created_by=created_by,
        title=safe_title[:300],
        conversation_id=conversation_id,
        agent_run_id=agent_run_id,
        model_name=model_name,
        status=STATUS_PLANNED,
        steps=steps,
    )


def get_run(db: Session, run_id: str) -> JournalRun | None:
    return db.get(JournalRun, run_id)


def find_by_agent_run(db: Session, agent_run_id: str) -> JournalRun | None:
    if not agent_run_id:
        return None
    return (
        db.query(JournalRun)
        .filter(JournalRun.agent_run_id == agent_run_id)
        .order_by(JournalRun.created_at.desc())
        .first()
    )


def list_runs(db: Session, matter_id: str, *, limit: int = 50) -> list[JournalRun]:
    return (
        db.query(JournalRun)
        .filter(JournalRun.matter_id == matter_id)
        .order_by(JournalRun.created_at.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )


def approve_run(db: Session, run: JournalRun, *, execute_stub: bool = True) -> JournalRun:
    """Approve a planned run. Optionally advance stub steps to completed (demo execute)."""
    if run.status in _TERMINAL:
        raise JournalError(f"run is {run.status}", status_code=400)
    if run.status not in _APPROVABLE and run.status != STATUS_APPROVED:
        raise JournalError(f"cannot approve from status {run.status}", status_code=400)
    run.status = STATUS_APPROVED
    run.updated_at = _now()
    for step in sorted(run.steps, key=lambda s: int(s.ordinal or 0)):
        if step.status in {STATUS_PLANNED, STATUS_AWAITING_HUMAN}:
            step.status = STATUS_APPROVED
    db.flush()
    if execute_stub:
        return execute_stub_run(db, run)
    return run


def execute_stub_run(db: Session, run: JournalRun) -> JournalRun:
    """Local demo execute: mark each step running then completed with outcome detail."""
    if run.status in {STATUS_CANCELLED, STATUS_FAILED}:
        raise JournalError(f"run is {run.status}", status_code=400)
    run.status = STATUS_RUNNING
    run.updated_at = _now()
    db.flush()
    steps = sorted(run.steps, key=lambda s: int(s.ordinal or 0))
    for step in steps:
        if step.status == STATUS_CANCELLED:
            continue
        started = _now()
        step.status = STATUS_RUNNING
        step.started_at = started
        db.flush()
        step.status = STATUS_COMPLETED
        step.finished_at = _now()
        if not (step.detail or "").strip():
            step.detail = f"Completed: {step.label}"
        else:
            step.detail = f"{step.detail.rstrip()}\n\nOutcome: {step.label} finished."
    run.status = STATUS_COMPLETED
    run.updated_at = _now()
    db.flush()
    return run


def reject_run(db: Session, run: JournalRun, reason: str = "") -> JournalRun:
    """Reject a planned run (fail-closed cancel with reject semantics)."""
    return cancel_run(db, run, reason=reason or "Rejected")


def cancel_run(db: Session, run: JournalRun, reason: str = "") -> JournalRun:
    if run.status in _TERMINAL and run.status != STATUS_CANCELLED:
        raise JournalError(f"run is {run.status}", status_code=400)
    if run.status not in _CANCELABLE and run.status != STATUS_CANCELLED:
        raise JournalError(f"cannot cancel from status {run.status}", status_code=400)
    run.status = STATUS_CANCELLED
    run.updated_at = _now()
    note = (reason or "Cancelled").strip()
    for step in run.steps:
        if step.status not in {STATUS_COMPLETED, STATUS_FAILED}:
            step.status = STATUS_CANCELLED
            if note and note not in (step.detail or ""):
                step.detail = f"{(step.detail or '').rstrip()}\n\n{note}".strip()
            step.finished_at = step.finished_at or _now()
    db.flush()
    return run


def update_step(
    db: Session,
    run: JournalRun,
    step: JournalStep,
    *,
    status: str | None = None,
    detail: str | None = None,
    label: str | None = None,
) -> JournalStep:
    if run.status == STATUS_CANCELLED:
        raise JournalError("run is cancelled", status_code=400)
    if status is not None:
        if status not in STEP_STATUSES:
            raise JournalError(f"invalid step status: {status}", status_code=400)
        step.status = status
        if status == STATUS_RUNNING and step.started_at is None:
            step.started_at = _now()
        if status in {STATUS_COMPLETED, STATUS_FAILED, STATUS_CANCELLED}:
            step.finished_at = step.finished_at or _now()
        if status == STATUS_AWAITING_HUMAN:
            run.status = STATUS_AWAITING_HUMAN
        elif status == STATUS_RUNNING and run.status in {STATUS_APPROVED, STATUS_PLANNED}:
            run.status = STATUS_RUNNING
        elif status == STATUS_FAILED:
            run.status = STATUS_FAILED
        elif status == STATUS_COMPLETED:
            others = [s for s in run.steps if s.id != step.id]
            if all(s.status in {STATUS_COMPLETED, STATUS_CANCELLED} for s in others):
                run.status = STATUS_COMPLETED
    if detail is not None:
        step.detail = str(detail)[:8000]
    if label is not None:
        cleaned = str(label).strip()
        if not cleaned:
            raise JournalError("step label required", status_code=400)
        step.label = cleaned[:200]
    run.updated_at = _now()
    db.flush()
    return step
