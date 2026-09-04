"""Playbook-vs-contract pipeline (Phase 5).

retrieve → classify vs issues → extract table → redline docx → compile memo →
challenger → (lawyer approve is a journal gate).

Deterministic local extract when no LLM is configured (no GPU required).
Never promotes to Libraries.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from donna_api.citations import pin_dict
from donna_api.docx_export import DOCX_MIME, XLSX_MIME, build_docx, build_review_xlsx
from donna_api.models import Chunk, File, Output
from donna_api.redline import RedlineEdit, apply_redline_edits, build_redline_docx, has_tracked_changes
from donna_api.review_tables import NOT_FOUND, file_source_text, verify_span
from donna_harness.challenger import challenge_draft

INFERENCE_MARK = "[counsel inference]"
PIPELINE_STAGES = (
    "retrieve",
    "classify",
    "extract",
    "redline",
    "compile_memo",
    "challenger",
    "lawyer_approve",
)


@dataclass
class IssueHit:
    issue_id: str
    prompt: str
    severity: str
    position: str
    fallback: str
    status: str  # found | gap | not_found
    value: str = ""
    quote: str = ""
    pin: dict[str, Any] | None = None
    classification: str = ""  # aligns | partial | gap
    assertion_kind: str = "counsel_inference"  # verified_pin | counsel_inference
    redline_find: str = ""
    redline_replace: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "prompt": self.prompt,
            "severity": self.severity,
            "position": self.position,
            "fallback": self.fallback,
            "status": self.status,
            "value": self.value,
            "quote": self.quote,
            "pin": self.pin,
            "classification": self.classification,
            "assertion_kind": self.assertion_kind,
            "redline_find": self.redline_find,
            "redline_replace": self.redline_replace,
        }


@dataclass
class PlaybookArtifacts:
    counsel_memo_docx: bytes = b""
    counsel_memo_text: str = ""
    redline_docx: bytes = b""
    review_xlsx: bytes = b""
    review_rows: list[dict[str, Any]] = field(default_factory=list)
    issues: list[IssueHit] = field(default_factory=list)
    pins: list[dict[str, Any]] = field(default_factory=list)
    challenger: dict[str, Any] = field(default_factory=dict)
    source_file_id: str | None = None
    source_filename: str = ""
    redline_has_tracked_changes: bool = False
    promoted: bool = False  # always False — human promote stays

    def to_summary(self) -> dict[str, Any]:
        return {
            "source_file_id": self.source_file_id,
            "source_filename": self.source_filename,
            "issue_count": len(self.issues),
            "verified_pins": sum(1 for i in self.issues if i.assertion_kind == "verified_pin"),
            "counsel_inferences": sum(
                1 for i in self.issues if i.assertion_kind == "counsel_inference"
            ),
            "counsel_memo_bytes": len(self.counsel_memo_docx),
            "redline_bytes": len(self.redline_docx),
            "review_xlsx_bytes": len(self.review_xlsx),
            "redline_has_tracked_changes": self.redline_has_tracked_changes,
            "promoted": False,
            "outputs": [
                "counsel_memo.docx" if self.counsel_memo_docx else None,
                "redline.docx" if self.redline_docx else None,
                "review_table" if self.review_xlsx else None,
            ],
            "challenger": self.challenger,
            "issues": [i.to_dict() for i in self.issues],
        }


def _issue_tokens(issue: dict[str, Any]) -> list[str]:
    raw = " ".join(
        [
            str(issue.get("prompt") or ""),
            str(issue.get("id") or ""),
            str(issue.get("position") or ""),
        ]
    )
    tokens = [t for t in re.split(r"\W+", raw.lower()) if len(t) >= 3]
    stop = {
        "the",
        "and",
        "for",
        "from",
        "this",
        "that",
        "with",
        "what",
        "how",
        "prefer",
        "firm",
        "position",
        "information",
        "agreement",
        "party",
        "parties",
    }
    return [t for t in tokens if t not in stop]


def select_contract_file(db: Session, matter_id: str) -> File | None:
    """Prefer a .docx vault file; else any non-deleted matter file."""
    files = (
        db.query(File)
        .filter(File.matter_id == matter_id, File.deleted_at.is_(None))
        .order_by(File.created_at.asc())
        .all()
    )
    if not files:
        return None
    for f in files:
        name = (f.filename or "").lower()
        mime = (f.mime or "").lower()
        if name.endswith(".docx") or "wordprocessingml" in mime:
            return f
    return files[0]


def classify_issue(source_text: str, issue: dict[str, Any]) -> IssueHit:
    """Keyword classify: aligns / partial / gap against firm position cues."""
    tokens = _issue_tokens(issue)
    low = (source_text or "").lower()
    hits = [t for t in tokens if t in low]
    position = str(issue.get("position") or "")
    fallback = str(issue.get("fallback") or "")
    prompt = str(issue.get("prompt") or "")
    severity = str(issue.get("severity") or "medium")
    issue_id = str(issue.get("id") or "")
    if len(hits) >= max(2, len(tokens) // 3):
        classification = "aligns" if len(hits) >= max(3, len(tokens) // 2) else "partial"
        status = "found"
    elif hits:
        classification = "partial"
        status = "found"
    else:
        classification = "gap"
        status = "not_found"
    return IssueHit(
        issue_id=issue_id,
        prompt=prompt,
        severity=severity,
        position=position,
        fallback=fallback,
        status=status,
        classification=classification,
    )


def _pick_quote(text: str, tokens: list[str]) -> str:
    if not text:
        return ""
    sentences = re.split(r"(?<=[.:;!?])\s+", text)
    for sent in sentences:
        low = sent.lower()
        if tokens and any(t in low for t in tokens):
            return sent.strip()[:400]
    low = text.lower()
    for t in tokens:
        idx = low.find(t)
        if idx >= 0:
            start = max(0, idx - 40)
            end = min(len(text), idx + len(t) + 160)
            return text[start:end].strip()[:400]
    return ""


def extract_issue(
    db: Session,
    *,
    matter_id: str,
    file_id: str,
    source_text: str,
    filename: str,
    issue: dict[str, Any],
    classified: IssueHit,
) -> IssueHit:
    """Extract a quote for the issue; verify_span or mark counsel inference."""
    tokens = _issue_tokens(issue)
    chunks = (
        db.query(Chunk)
        .filter(Chunk.matter_id == matter_id, Chunk.file_id == file_id)
        .order_by(Chunk.ordinal, Chunk.locator)
        .all()
    )
    best_quote = ""
    best_chunk: Chunk | None = None
    best_score = 0
    for ch in chunks:
        hay = (ch.text or "").lower()
        score = sum(1 for t in tokens if t in hay)
        if score > best_score:
            best_score = score
            best_chunk = ch
            best_quote = _pick_quote(ch.text or "", tokens)

    if not best_quote:
        best_quote = _pick_quote(source_text, tokens)

    hit = classified
    if not best_quote:
        hit.status = "not_found"
        hit.value = NOT_FOUND
        hit.assertion_kind = "counsel_inference"
        hit.redline_find = ""
        hit.redline_replace = str(issue.get("fallback") or issue.get("position") or "")
        return hit

    span = verify_span(source_text, best_quote)
    if span is None:
        # Try a shorter verified substring
        for size in (120, 80, 40):
            candidate = best_quote[:size]
            span = verify_span(source_text, candidate)
            if span is not None:
                best_quote = candidate
                break

    if span is None:
        hit.status = "gap"
        hit.value = best_quote[:400]
        hit.quote = best_quote[:400]
        hit.assertion_kind = "counsel_inference"
        hit.pin = None
    else:
        start, end = span
        pin = pin_dict(
            file_id=file_id,
            chunk_id=best_chunk.id if best_chunk else None,
            ordinal=int(best_chunk.ordinal or 0) if best_chunk else 0,
            locator=(best_chunk.locator if best_chunk else "") or "",
            filename=filename,
            start=start,
            end=end,
            snippet=best_quote,
            source="playbook_extract",
        )
        pin["quote"] = best_quote
        hit.status = "found"
        hit.value = best_quote[:4000]
        hit.quote = best_quote
        hit.pin = pin
        hit.assertion_kind = "verified_pin"

    # Redline suggestion when classification is gap/partial: propose fallback language.
    if hit.classification in {"gap", "partial"} and (hit.fallback or hit.position):
        hit.redline_find = (hit.quote or best_quote or "")[:200]
        hit.redline_replace = (hit.fallback or hit.position)[:500]
    return hit


def compile_memo_text(
    *,
    playbook_name: str,
    jurisdiction: str,
    filename: str,
    issues: list[IssueHit],
) -> tuple[str, list[dict[str, Any]]]:
    """Build counsel memo body. Every assertion cites a pin or is marked inference."""
    pins: list[dict[str, Any]] = []
    pin_index: dict[str, int] = {}
    lines: list[str] = [
        f"# Counsel memo — {playbook_name}",
        f"Jurisdiction: {jurisdiction or 'unspecified'}",
        f"Source: {filename or 'matter vault'}",
        "",
        "## Issues",
    ]
    for issue in issues:
        cite = ""
        if issue.assertion_kind == "verified_pin" and issue.pin:
            key = str(issue.pin.get("chunk_id") or issue.pin.get("start") or issue.issue_id)
            if key not in pin_index:
                pins.append(issue.pin)
                pin_index[key] = len(pins)
            cite = f" [{pin_index[key]}]"
            assertion = (
                f"**{issue.issue_id}** ({issue.severity}): {issue.value or issue.quote}"
                f"{cite}. Classification: {issue.classification}."
            )
        else:
            assertion = (
                f"**{issue.issue_id}** ({issue.severity}): {INFERENCE_MARK} "
                f"{issue.value or issue.position or 'No vault support found.'} "
                f"Firm position: {issue.position} Fallback: {issue.fallback}"
            )
        lines.append(assertion)
        lines.append("")
    lines.append("## Summary")
    verified = sum(1 for i in issues if i.assertion_kind == "verified_pin")
    inferences = sum(1 for i in issues if i.assertion_kind == "counsel_inference")
    lines.append(
        f"Verified citations: {verified}. Counsel inferences (require lawyer review): {inferences}."
    )
    return "\n".join(lines).strip() + "\n", pins


def build_review_schema(issues: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {"key": "issue_id", "label": "Issue", "type": "text", "prompt": ""},
        {"key": "severity", "label": "Severity", "type": "text", "prompt": ""},
        {"key": "classification", "label": "Classification", "type": "text", "prompt": ""},
        {"key": "extract", "label": "Extract", "type": "text", "prompt": ""},
        {"key": "assertion_kind", "label": "Assertion", "type": "text", "prompt": ""},
        {"key": "position", "label": "Firm position", "type": "text", "prompt": ""},
        {"key": "fallback", "label": "Fallback", "type": "text", "prompt": ""},
    ]


def build_review_rows(issues: list[IssueHit], *, file_id: str, filename: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, issue in enumerate(issues):
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "issue_id",
                "field_value": issue.issue_id,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "severity",
                "field_value": issue.severity,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "classification",
                "field_value": issue.classification,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "extract",
                "field_value": issue.value or NOT_FOUND,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "assertion_kind",
                "field_value": issue.assertion_kind,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "position",
                "field_value": issue.position,
            }
        )
        rows.append(
            {
                "row_index": idx,
                "file_id": file_id,
                "locator": filename,
                "field_key": "fallback",
                "field_value": issue.fallback,
            }
        )
    return rows


def propose_redline_edits(issues: list[IssueHit]) -> list[RedlineEdit]:
    edits: list[RedlineEdit] = []
    for issue in issues:
        if not issue.redline_find or not issue.redline_replace:
            continue
        if issue.redline_find.strip() == issue.redline_replace.strip():
            continue
        edits.append(
            RedlineEdit(
                find=issue.redline_find,
                replace=issue.redline_replace,
                comment=f"{issue.issue_id}: {issue.fallback or issue.position}",
                author="Donna",
            )
        )
    return edits


def run_playbook_pipeline(
    db: Session,
    *,
    matter_id: str,
    playbook: Any,
    source_docx: bytes | None = None,
    actor_id: str = "",
) -> PlaybookArtifacts:
    """Execute the Phase 5 pipeline (no Libraries promote)."""
    issues_def = list(getattr(playbook, "issues", None) or [])
    artifacts = PlaybookArtifacts(promoted=False)
    if not issues_def:
        artifacts.counsel_memo_text = f"{INFERENCE_MARK} Playbook has no issues defined.\n"
        artifacts.counsel_memo_docx = build_docx(
            title=f"Counsel memo — {playbook.name}",
            body=artifacts.counsel_memo_text,
            pins=[],
        )
        return artifacts

    f = select_contract_file(db, matter_id)
    source_text = ""
    filename = ""
    file_id = ""
    if f is not None:
        source_text, _chunks = file_source_text(db, f.id)
        filename = f.filename or ""
        file_id = f.id
        artifacts.source_file_id = f.id
        artifacts.source_filename = filename

    # classify + extract
    hits: list[IssueHit] = []
    for issue in issues_def:
        classified = classify_issue(source_text, issue if isinstance(issue, dict) else issue.to_dict())
        if file_id:
            hit = extract_issue(
                db,
                matter_id=matter_id,
                file_id=file_id,
                source_text=source_text,
                filename=filename,
                issue=issue if isinstance(issue, dict) else issue.to_dict(),
                classified=classified,
            )
        else:
            classified.status = "not_found"
            classified.value = NOT_FOUND
            classified.assertion_kind = "counsel_inference"
            classified.redline_replace = classified.fallback or classified.position
            hit = classified
        hits.append(hit)
    artifacts.issues = hits

    # review grid
    schema = build_review_schema(issues_def)
    rows = build_review_rows(hits, file_id=file_id, filename=filename)
    artifacts.review_rows = rows
    artifacts.review_xlsx = build_review_xlsx(schema, rows)

    # redline
    if bool(getattr(playbook, "redline", True)):
        edits = propose_redline_edits(hits)
        if source_docx:
            artifacts.redline_docx = apply_redline_edits(source_docx, edits)
        else:
            # Build from vault text so tracked changes still appear when edits exist.
            body = source_text[:20000] if source_text else "\n\n".join(
                (h.quote or h.position or h.issue_id) for h in hits
            )
            # Ensure find text exists in body for tracked changes when we only have quotes.
            if edits and body:
                for ed in edits:
                    if ed.find and ed.find not in body:
                        body = body + "\n\n" + ed.find
            artifacts.redline_docx = build_redline_docx(
                title=f"Redline — {playbook.name}",
                body=body or f"(no source text for {playbook.key})",
                edits=edits,
            )
        artifacts.redline_has_tracked_changes = has_tracked_changes(artifacts.redline_docx)

    # memo + challenger
    memo_text, pins = compile_memo_text(
        playbook_name=str(getattr(playbook, "name", "") or playbook.key),
        jurisdiction=str(getattr(playbook, "jurisdiction", "") or ""),
        filename=filename,
        issues=hits,
    )
    challenged = challenge_draft(memo_text, mode="flag")
    # Re-mark any leftover unverified claim sentences as counsel inference.
    cleaned = challenged.cleaned
    artifacts.challenger = challenged.to_dict()
    artifacts.counsel_memo_text = cleaned
    artifacts.pins = pins
    # Ensure every non-cited assertion line carries the inference mark.
    final_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("Jurisdiction") or stripped.startswith("Source"):
            final_lines.append(line)
            continue
        if re.search(r"\[\d+\]", stripped) or INFERENCE_MARK in stripped:
            final_lines.append(line)
            continue
        if stripped.startswith("Verified citations") or stripped.startswith("##"):
            final_lines.append(line)
            continue
        if "«UNVERIFIED:" in stripped:
            inner = stripped.replace("«UNVERIFIED:", "").rstrip("»").strip()
            final_lines.append(f"{INFERENCE_MARK} {inner}")
            continue
        final_lines.append(f"{INFERENCE_MARK} {line}" if stripped else line)
    artifacts.counsel_memo_text = "\n".join(final_lines).strip() + "\n"
    artifacts.counsel_memo_docx = build_docx(
        title=f"Counsel memo — {getattr(playbook, 'name', playbook.key)}",
        body=artifacts.counsel_memo_text,
        pins=pins,
    )
    artifacts.promoted = False
    _ = actor_id  # reserved for audit; promote never called here
    return artifacts


def store_playbook_outputs(
    db: Session,
    *,
    matter_id: str,
    actor_id: str,
    artifacts: PlaybookArtifacts,
) -> list[Output]:
    """Persist counsel memo / redline / review grid as matter outputs (no promote)."""
    outs: list[Output] = []

    def _add(filename: str, mime: str, data: bytes, text: str = "") -> Output:
        # Store binary as base64 in text_body when object store is not used here.
        # Downstream download can decode; text memos keep plain text too.
        if mime.startswith("text/") or filename.endswith(".md"):
            body = text or data.decode("utf-8", errors="replace")
        else:
            body = base64.b64encode(data).decode("ascii") if data else (text or "")
        rec = Output(
            matter_id=matter_id,
            filename=filename,
            mime=mime,
            text_body=body,
            byte_size=len(data) if data else len(body.encode("utf-8")),
            created_by=actor_id or "",
        )
        db.add(rec)
        db.flush()
        outs.append(rec)
        return rec

    if artifacts.counsel_memo_docx:
        _add(
            "counsel_memo.docx",
            DOCX_MIME,
            artifacts.counsel_memo_docx,
            text=artifacts.counsel_memo_text,
        )
    if artifacts.redline_docx:
        _add("redline.docx", DOCX_MIME, artifacts.redline_docx)
    if artifacts.review_xlsx:
        _add("review_table.xlsx", XLSX_MIME, artifacts.review_xlsx)
    # Also keep a JSON sidecar for the review grid (easy for UI / tests).
    _add(
        "review_grid.json",
        "application/json",
        json.dumps(
            {"rows": artifacts.review_rows, "issues": [i.to_dict() for i in artifacts.issues]},
            ensure_ascii=False,
        ).encode("utf-8"),
        text=json.dumps(
            {"rows": artifacts.review_rows, "issues": [i.to_dict() for i in artifacts.issues]},
            ensure_ascii=False,
        ),
    )
    return outs
