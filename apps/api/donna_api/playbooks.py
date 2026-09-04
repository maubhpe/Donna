"""Playbook catalog + Phase 5 playbook-vs-contract runner.

YAML contract: issues / position / fallback / redline / outputs / gates.
Pipeline: retrieve → classify → extract → redline → compile memo → challenger →
lawyer approve. Local-only; never promotes to Libraries (human promote stays).
"""

from __future__ import annotations

import json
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
from donna_api.playbook_runtime import (
    PIPELINE_STAGES,
    run_playbook_pipeline,
    store_playbook_outputs,
)

_PACKAGED = Path(__file__).resolve().parent / "playbook_defs"
_REPO_PLAYBOOKS = Path(__file__).resolve().parents[3] / "config" / "playbooks"

# Default pipeline labels (lawyer-facing job titles, not three task_class stubs).
_STAGE_META: dict[str, dict[str, str]] = {
    "retrieve": {
        "label": "Retrieve",
        "detail": "Gather contract passages from the matter vault for playbook issues.",
    },
    "classify": {
        "label": "Classify issues",
        "detail": "Classify each playbook issue against the contract (aligns / partial / gap).",
    },
    "extract": {
        "label": "Extract table",
        "detail": "Extract answers per issue into the review grid with verified pins.",
    },
    "redline": {
        "label": "Redline",
        "detail": "Produce OOXML redline.docx with tracked changes where positions diverge.",
    },
    "compile_memo": {
        "label": "Compile memo",
        "detail": "Compile counsel_memo.docx; every assertion cites a pin or counsel inference.",
    },
    "challenger": {
        "label": "Challenger",
        "detail": "Challenge draft claims; flag unverified sentences before lawyer review.",
    },
    "lawyer_approve": {
        "label": "Lawyer approve",
        "detail": "Human gate: lawyer reviews memo, grid, and redline before accepting.",
    },
}


@dataclass
class PlaybookIssue:
    id: str
    prompt: str
    severity: str = "medium"
    position: str = ""
    fallback: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "severity": self.severity,
            "position": self.position,
            "fallback": self.fallback,
        }


@dataclass
class PlaybookGate:
    after: str
    type: str = "lawyer_approve"

    def to_dict(self) -> dict[str, Any]:
        return {"after": self.after, "type": self.type}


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
    jurisdiction: str = ""
    aliases: list[str] = field(default_factory=list)
    issues: list[PlaybookIssue] = field(default_factory=list)
    redline: bool = True
    outputs: list[str] = field(default_factory=list)
    gates: list[PlaybookGate] = field(default_factory=list)
    steps: list[PlaybookStepDef] = field(default_factory=list)
    source_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "jurisdiction": self.jurisdiction,
            "aliases": list(self.aliases),
            "issues": [i.to_dict() for i in self.issues],
            "redline": self.redline,
            "outputs": list(self.outputs),
            "gates": [g.to_dict() for g in self.gates],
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
    for p in (_REPO_PLAYBOOKS, _PACKAGED):
        if p not in dirs:
            dirs.append(p)
    return dirs


def _parse_issues(raw: Any) -> list[PlaybookIssue]:
    if not isinstance(raw, list):
        return []
    out: list[PlaybookIssue] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        iid = str(item.get("id") or "").strip().lower().replace(" ", "_")
        prompt = str(item.get("prompt") or "").strip()
        if not iid or not prompt:
            continue
        out.append(
            PlaybookIssue(
                id=iid[:120],
                prompt=prompt[:4000],
                severity=str(item.get("severity") or "medium").strip().lower()[:32],
                position=str(item.get("position") or "")[:4000],
                fallback=str(item.get("fallback") or "")[:4000],
            )
        )
    return out


def _parse_gates(raw: Any) -> list[PlaybookGate]:
    if not isinstance(raw, list):
        return []
    out: list[PlaybookGate] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        after = str(item.get("after") or "").strip().lower()
        if not after:
            continue
        out.append(
            PlaybookGate(
                after=after[:64],
                type=str(item.get("type") or "lawyer_approve").strip().lower()[:64],
            )
        )
    return out


def _pipeline_steps(pb_issues: list[PlaybookIssue], redline: bool, gates: list[PlaybookGate]) -> list[PlaybookStepDef]:
    """Build journal steps from the Phase 5 pipeline (not three task_class labels)."""
    gate_after = {g.after for g in gates}
    stages = list(PIPELINE_STAGES)
    if not redline:
        stages = [s for s in stages if s != "redline"]
    # YAML `after: extract` means pause *before* the following stage (not on extract itself).
    # Final lawyer_approve is always gated.
    steps: list[PlaybookStepDef] = []
    for i, stage in enumerate(stages):
        meta = _STAGE_META.get(stage) or {"label": stage.title(), "detail": ""}
        steps.append(
            PlaybookStepDef(
                id=stage,
                label=meta["label"],
                detail=meta["detail"],
                task_class="",  # Phase 5: not three task_class labels
                gate=(stage == "lawyer_approve"),
                order=i,
            )
        )
    if gate_after:
        id_to_idx = {s.id: idx for idx, s in enumerate(steps)}
        for g in gates:
            if g.after in id_to_idx:
                idx = id_to_idx[g.after]
                if idx + 1 < len(steps):
                    steps[idx + 1].gate = True
                    if "Requires approval" not in steps[idx + 1].detail:
                        steps[idx + 1].detail = (
                            f"{steps[idx + 1].detail.rstrip()}\n\nRequires approval before this step."
                        ).strip()
    for s in steps:
        if s.id == "lawyer_approve":
            s.gate = True
    _ = pb_issues  # issues drive extract content, not step count
    return steps


def _parse_playbook(raw: dict, *, source: Path | None = None) -> PlaybookDef | None:
    if not isinstance(raw, dict):
        return None
    key = str(raw.get("key") or "").strip().lower()
    name = str(raw.get("name") or "").strip()
    if not key or not name:
        return None

    issues = _parse_issues(raw.get("issues"))
    gates = _parse_gates(raw.get("gates"))
    redline = bool(raw.get("redline", True))
    outputs_raw = raw.get("outputs") or []
    outputs = [str(o).strip() for o in outputs_raw if str(o).strip()] if isinstance(outputs_raw, list) else []
    if not outputs:
        outputs = ["counsel_memo.docx", "review_table"]
        if redline:
            outputs.insert(1, "redline.docx")

    # Prefer issues-based pipeline. Legacy `steps:` with only task_class labels is rejected
    # when issues are present; if neither issues nor usable legacy steps, fail.
    legacy_steps_raw = raw.get("steps") or []
    if issues:
        steps = _pipeline_steps(issues, redline, gates)
    elif isinstance(legacy_steps_raw, list) and legacy_steps_raw:
        # Stop condition: three task_class labels alone are not a Phase 5 playbook.
        # Still parse for catastrophic empty catalogs in older fixtures — but mark empty issues.
        steps = []
        for i, item in enumerate(legacy_steps_raw):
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
        # Legacy-only definitions are not Phase 5 — refuse to load as catalog entries
        # when they look like the old Research/Review/Draft triad with task_class only.
        labels = {s.label.lower() for s in steps}
        if labels <= {"research", "review", "draft"} and all(s.task_class for s in steps) and not issues:
            return None
    else:
        return None

    aliases = [str(a).strip().lower() for a in (raw.get("aliases") or []) if str(a).strip()]
    if key not in aliases:
        aliases = [key, *aliases]
    return PlaybookDef(
        key=key[:120],
        name=name[:200],
        description=str(raw.get("description") or "").strip()[:2000],
        version=int(raw.get("version") or 1),
        jurisdiction=str(raw.get("jurisdiction") or "").strip()[:120],
        aliases=aliases,
        issues=issues,
        redline=redline,
        outputs=outputs,
        gates=gates,
        steps=sorted(steps, key=lambda s: s.order),
        source_path=str(source) if source else "",
    )


def load_playbooks(config: dict | None = None) -> list[PlaybookDef]:
    """Load YAML/JSON playbooks. Later dirs do not override earlier keys."""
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
    if not playbook.issues:
        raise PlaybookError(
            "playbook has no issues — Phase 5 requires issues/position/fallback (not task_class labels)",
            status_code=400,
        )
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
    if not run.playbook_key:
        return set()
    pb = get_playbook(run.playbook_key, config)
    if pb is None:
        return set()
    return {i for i, s in enumerate(sorted(pb.steps, key=lambda x: x.order)) if s.gate}


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


def _load_source_docx(db: Session, matter_id: str, config: dict | None) -> bytes | None:
    """Best-effort load of source .docx bytes from object store; None if unavailable."""
    from donna_api.playbook_runtime import select_contract_file

    f = select_contract_file(db, matter_id)
    if f is None:
        return None
    name = (f.filename or "").lower()
    mime = (f.mime or "").lower()
    if not (name.endswith(".docx") or "wordprocessingml" in mime):
        return None
    if not f.object_key or not config:
        return None
    try:
        from donna_api.models import ObjectStoreConfig
        from donna_api.s3store import get_bytes, target_from_row

        row = db.query(ObjectStoreConfig).filter(ObjectStoreConfig.org_id == f.org_id).first()
        target = target_from_row(row, config)
        return get_bytes(target, config, f.object_key)
    except Exception:
        return None


def execute_playbook_run(
    db: Session,
    run: JournalRun,
    *,
    config: dict | None = None,
) -> JournalRun:
    """Advance playbook steps; run pipeline once before first gate / on continuation.

    Sensitive gated steps pause as awaiting_human. Pipeline artifacts are produced
    when the extract stage completes (before mid-run gate) and refreshed after
    subsequent approvals as needed. Never calls promote.
    """
    if run.status in {STATUS_CANCELLED, STATUS_FAILED}:
        raise JournalError(f"run is {run.status}", status_code=400)
    pb = get_playbook(run.playbook_key or "", config) if run.playbook_key else None
    if pb is None:
        raise JournalError("playbook not found", status_code=404)

    gates = gate_ordinals_for_run(run, config)
    run.status = STATUS_RUNNING
    run.updated_at = _now()
    db.flush()
    steps = sorted(run.steps, key=lambda s: int(s.ordinal or 0))
    artifacts_summary: dict[str, Any] | None = None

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
                    f"{(step.detail or '').rstrip()}\n\nRequires approval before this step."
                ).strip()
            db.flush()
            return run

        started = _now()
        step.status = STATUS_RUNNING
        step.started_at = step.started_at or started
        db.flush()

        step_id = ""
        if pb and ordinal < len(pb.steps):
            step_id = pb.steps[ordinal].id

        # Run the heavy pipeline when we finish extract (or compile_memo if no prior).
        if step_id in {"extract", "compile_memo", "redline", "challenger"} and artifacts_summary is None:
            source_docx = _load_source_docx(db, run.matter_id, config)
            artifacts = run_playbook_pipeline(
                db,
                matter_id=run.matter_id,
                playbook=pb,
                source_docx=source_docx,
                actor_id=run.created_by or "",
            )
            # Persist outputs once (no promote).
            store_playbook_outputs(
                db,
                matter_id=run.matter_id,
                actor_id=run.created_by or "",
                artifacts=artifacts,
            )
            artifacts_summary = artifacts.to_summary()
            # Deliberately never call donna_api.promote.*

        outcome = f"Playbook `{run.playbook_key or ''}` · Completed: {step.label}"
        if artifacts_summary and step_id in {"extract", "compile_memo", "redline", "challenger"}:
            outcome += (
                f"\n\nArtifacts: memo={artifacts_summary.get('counsel_memo_bytes', 0)}B "
                f"redline={artifacts_summary.get('redline_bytes', 0)}B "
                f"grid={artifacts_summary.get('review_xlsx_bytes', 0)}B "
                f"tracked_changes={artifacts_summary.get('redline_has_tracked_changes')} "
                f"promoted=false"
            )
            if step_id == "challenger" and artifacts_summary.get("challenger"):
                ch = artifacts_summary["challenger"]
                outcome += (
                    f"\nChallenger: verified={ch.get('verified_count')} "
                    f"unverified={ch.get('unverified_count')}"
                )
        if not (step.detail or "").strip():
            step.detail = outcome
        elif "Outcome:" not in (step.detail or ""):
            step.detail = f"{step.detail.rstrip()}\n\nOutcome: {outcome}"
        step.status = STATUS_COMPLETED
        step.finished_at = _now()
        db.flush()

    run.status = STATUS_COMPLETED
    run.updated_at = _now()
    db.flush()
    return run


def resolve_slash_playbook(text: str, config: dict | None = None) -> PlaybookDef | None:
    """Match `/nda`, `/msa`, `/dpa`, `/playbook <key>` composer intents."""
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return None
    parts = raw[1:].split()
    if not parts:
        return None
    cmd = parts[0].lower().strip("/")
    arg = parts[1].lower() if len(parts) > 1 else ""
    if cmd in {"nda", "nondisclosure", "msa", "dpa"}:
        return get_playbook(cmd if cmd != "nondisclosure" else "nda", config)
    if cmd in {"playbook", "pb"}:
        if arg:
            return get_playbook(arg, config)
        pb = get_playbook("nda", config)
        if pb is not None:
            return pb
        catalog = load_playbooks(config)
        return catalog[0] if catalog else None
    return get_playbook(cmd, config)
