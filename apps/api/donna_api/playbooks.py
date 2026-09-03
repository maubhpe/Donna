"""Playbook catalog + single-agent runner (cw-4).

Playbooks are YAML definitions with job-title steps. Starting one creates a
journal run (plan → Approve & run). Execution is a sequential in-product graph
(LangGraph-equivalent): nodes = steps, edges = ordinal order, with mid-run
human gates for sensitive steps. Local-only; no cloud; no secrets. Promote is cw-5 (separate human gate).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

from donna_api.journal import (
    STATUS_APPROVED,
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

_PACKAGED = Path(__file__).resolve().parent / "playbook_defs"
_REPO_PLAYBOOKS = Path(__file__).resolve().parents[3] / "config" / "playbooks"


@dataclass
class PlaybookStepDef:
    id: str
    label: str
    detail: str = ""
    task_class: str = ""
    gate: bool = False
    order: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "detail": self.detail,
            "task_class": self.task_class,
            "gate": self.gate,
            "order": self.order,
        }


@dataclass
class PlaybookDef:
    key: str
    name: str
    description: str = ""
    version: int = 1
    aliases: list[str] = field(default_factory=list)
    steps: list[PlaybookStepDef] = field(default_factory=list)
    source_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "aliases": list(self.aliases),
            "steps": [s.to_dict() for s in self.steps],
        }


class PlaybookError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _playbook_dirs(config: dict | None = None) -> list[Path]:
    dirs: list[Path] = []
    if config:
        paths = config.get("paths") or {}
        raw = paths.get("playbooks") or ""
        if raw:
            dirs.append(Path(str(raw)).expanduser())
    # Repo config first (source of truth), then packaged fallback for tests/images.
    for p in (_REPO_PLAYBOOKS, _PACKAGED):
        if p not in dirs:
            dirs.append(p)
    return dirs


def _parse_playbook(raw: dict, *, source: Path | None = None) -> PlaybookDef | None:
    if not isinstance(raw, dict):
        return None
    key = str(raw.get("key") or "").strip().lower()
    name = str(raw.get("name") or "").strip()
    if not key or not name:
        return None
    steps_raw = raw.get("steps") or []
    if not isinstance(steps_raw, list) or not steps_raw:
        return None
    steps: list[PlaybookStepDef] = []
    for i, item in enumerate(steps_raw):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        if not label:
            continue
        sid = str(item.get("id") or label).strip().lower().replace(" ", "_")
        steps.append(
            PlaybookStepDef(
                id=sid[:80],
                label=label[:200],
                detail=str(item.get("detail") or "")[:8000],
                task_class=str(item.get("task_class") or "").strip().lower()[:64],
                gate=bool(item.get("gate") or item.get("requires_approval")),
                order=int(item.get("order") if item.get("order") is not None else i),
            )
        )
    if not steps:
        return None
    aliases = [str(a).strip().lower() for a in (raw.get("aliases") or []) if str(a).strip()]
    if key not in aliases:
        aliases = [key, *aliases]
    return PlaybookDef(
        key=key[:120],
        name=name[:200],
        description=str(raw.get("description") or "").strip()[:2000],
        version=int(raw.get("version") or 1),
        aliases=aliases,
        steps=sorted(steps, key=lambda s: s.order),
        source_path=str(source) if source else "",
    )


def load_playbooks(config: dict | None = None) -> list[PlaybookDef]:
    """Load YAML/JSON playbooks from configured dirs. Later dirs do not override earlier keys."""
    seen: set[str] = set()
    out: list[PlaybookDef] = []
    for directory in _playbook_dirs(config):
        if not directory.is_dir():
            continue
        files = sorted(
            list(directory.glob("*.yaml"))
            + list(directory.glob("*.yml"))
            + list(directory.glob("*.json"))
        )
        for path in files:
            if path.name.lower().startswith("readme"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
                if path.suffix.lower() == ".json":
                    import json

                    raw = json.loads(text)
                else:
                    raw = yaml.safe_load(text)
            except Exception:
                continue
            pb = _parse_playbook(raw or {}, source=path)
            if pb is None or pb.key in seen:
                continue
            seen.add(pb.key)
            out.append(pb)
    out.sort(key=lambda p: p.name.lower())
    return out


def get_playbook(key: str, config: dict | None = None) -> PlaybookDef | None:
    want = (key or "").strip().lower()
    if not want:
        return None
    for pb in load_playbooks(config):
        if pb.key == want or want in pb.aliases:
            return pb
    return None


def playbook_steps_for_journal(pb: PlaybookDef) -> list[dict]:
    """Map playbook steps to journal create_run step dicts (job titles + task_class)."""
    steps: list[dict] = []
    for i, s in enumerate(pb.steps):
        detail = s.detail
        if s.gate:
            note = "Requires approval before this step."
            detail = f"{detail.rstrip()}\n\n{note}".strip() if detail else note
        steps.append(
            {
                "order": i,
                "label": s.label,
                "detail": detail,
                "status": STATUS_PLANNED,
                "task_class": s.task_class,
                "gate": s.gate,
                "step_id": s.id,
            }
        )
    return steps


def propose_playbook_run(
    db: Session,
    *,
    playbook: PlaybookDef,
    matter_id: str,
    org_id: str,
    created_by: str,
    conversation_id: str | None = None,
    model_name: str = "",
    config: dict | None = None,
    title: str = "",
) -> JournalRun:
    """Create a planned journal run from a playbook (does not execute)."""
    return create_run(
        db,
        matter_id=matter_id,
        org_id=org_id,
        created_by=created_by,
        title=(title or playbook.name or playbook.key)[:300],
        playbook_key=playbook.key,
        conversation_id=conversation_id,
        model_name=model_name,
        status=STATUS_PLANNED,
        config=config,
        steps=playbook_steps_for_journal(playbook),
    )


def gate_ordinals_for_run(run: JournalRun, config: dict | None = None) -> set[int]:
    """Ordinals that require a mid-run human gate (from playbook def)."""
    if not run.playbook_key:
        return set()
    pb = get_playbook(run.playbook_key, config)
    if pb is None:
        return set()
    return {i for i, s in enumerate(sorted(pb.steps, key=lambda x: x.order)) if s.gate}


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


def execute_playbook_run(
    db: Session,
    run: JournalRun,
    *,
    config: dict | None = None,
) -> JournalRun:
    """Sequential single-agent runner (LangGraph-equivalent): advance steps; pause on gates.

    Completed steps are skipped. A gated step still in ``planned`` pauses the run
    as ``awaiting_human``. After Approve & run clears the gate (step → approved),
    that step executes and the runner continues.
    """
    if run.status in {STATUS_CANCELLED, STATUS_FAILED}:
        raise JournalError(f"run is {run.status}", status_code=400)
    gates = gate_ordinals_for_run(run, config)
    run.status = STATUS_RUNNING
    run.updated_at = _now()
    db.flush()
    steps = sorted(run.steps, key=lambda s: int(s.ordinal or 0))
    for step in steps:
        if step.status in {STATUS_COMPLETED, STATUS_CANCELLED, STATUS_FAILED}:
            continue
        ordinal = int(step.ordinal or 0)
        # Mid-run gate: pause before executing a sensitive step still in planned.
        if ordinal in gates and step.status in {STATUS_PLANNED, STATUS_AWAITING_HUMAN}:
            step.status = STATUS_AWAITING_HUMAN
            run.status = STATUS_AWAITING_HUMAN
            run.updated_at = _now()
            if "Requires approval" not in (step.detail or ""):
                step.detail = (
                    f"{(step.detail or '').rstrip()}\n\nRequires approval before this step."
                ).strip()
            db.flush()
            return run
        # APPROVED (including gate cleared) or non-gated planned → execute.
        started = _now()
        step.status = STATUS_RUNNING
        step.started_at = step.started_at or started
        db.flush()
        # Local stub outcome (no LLM egress). Real specialist wiring stays in orchestrate.
        if not (step.detail or "").strip():
            step.detail = f"Playbook `{run.playbook_key or ''}` · Completed: {step.label}".strip()
        elif "Outcome:" not in (step.detail or ""):
            step.detail = f"{step.detail.rstrip()}\n\nOutcome: {step.label} finished."
        step.status = STATUS_COMPLETED
        step.finished_at = _now()
        db.flush()
    run.status = STATUS_COMPLETED
    run.updated_at = _now()
    db.flush()
    return run


def resolve_slash_playbook(text: str, config: dict | None = None) -> PlaybookDef | None:
    """Match `/nda`, `/playbook`, `/playbook nda` style intents (LA composer)."""
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return None
    parts = raw[1:].split()
    if not parts:
        return None
    cmd = parts[0].lower().strip("/")
    arg = parts[1].lower() if len(parts) > 1 else ""
    if cmd in {"nda", "nondisclosure"}:
        return get_playbook("nda", config)
    if cmd in {"playbook", "pb"}:
        if arg:
            return get_playbook(arg, config)
        # Bare /playbook → default starter when present
        pb = get_playbook("nda", config)
        if pb is not None:
            return pb
        catalog = load_playbooks(config)
        return catalog[0] if catalog else None
    return get_playbook(cmd, config)
