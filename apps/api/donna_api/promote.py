"""Governed promote-to-library (cw-5).

Propose → scrub preview → human Approve/Reject → Library collection land.
L2: approved Library copy is firm-only (no Matter FK/link / Matter metadata).
Never silent firm RAG. Local-only; no vault upload; no new egress; fail-closed.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from donna_api.models import (
    File,
    LibraryCollection,
    LibraryItem,
    Matter,
    Output,
    PromoteProposal,
)

STATUS_PROPOSED = "proposed"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"
STATUS_CANCELLED = "cancelled"

PROPOSAL_STATUSES = frozenset(
    {STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_CANCELLED}
)
_TERMINAL = frozenset({STATUS_APPROVED, STATUS_REJECTED, STATUS_CANCELLED})
_APPROVABLE = frozenset({STATUS_PROPOSED})

SOURCE_KINDS = frozenset({"file", "knowledge", "output"})

DEFAULT_COLLECTIONS: tuple[tuple[str, str, str], ...] = (
    ("legislation", "Legislation", "Statutes, regulations, and official guidance."),
    ("forms", "Forms", "Reusable firm forms and templates."),
    ("precedents", "Precedents", "Approved precedents and playbook-derived knowledge."),
)

# Scrub patterns — strip credential-looking spans from previews (ids/status stay).
_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization)\s*[:=]\s*\S+"),
    re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"),
    re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)

_MAX_PREVIEW = 4000
_MAX_BODY = 20000


class PromoteError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def scrub_text(raw: str, *, max_len: int = _MAX_PREVIEW) -> str:
    """Redact secret-looking spans and truncate for human review / library land."""
    text = (raw or "").replace("\x00", " ")
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    text = text.strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def ensure_default_collections(db: Session, org_id: str) -> list[LibraryCollection]:
    """Seed default org shelves on first Libraries visit only (not matter vault).

    If the org already has any collection, do not recreate deleted defaults — B6 CRUD
    can remove shelves without them silently returning on the next list.
    """
    existing_rows = (
        db.query(LibraryCollection).filter(LibraryCollection.org_id == org_id).all()
    )
    if existing_rows:
        return list(existing_rows)
    out: list[LibraryCollection] = []
    for key, name, desc in DEFAULT_COLLECTIONS:
        row = LibraryCollection(org_id=org_id, key=key, name=name, description=desc)
        db.add(row)
        db.flush()
        out.append(row)
    return out


def get_collection_by_key(db: Session, org_id: str, key: str) -> LibraryCollection | None:
    ensure_default_collections(db, org_id)
    row = (
        db.query(LibraryCollection)
        .filter(LibraryCollection.org_id == org_id, LibraryCollection.key == key)
        .first()
    )
    if row is not None:
        return row
    # Promote target missing after a B6 delete — recreate that one default shelf only.
    defaults = {k: (n, d) for k, n, d in DEFAULT_COLLECTIONS}
    if key in defaults:
        name, desc = defaults[key]
        row = LibraryCollection(org_id=org_id, key=key, name=name, description=desc)
        db.add(row)
        db.flush()
        return row
    return None


def can_approve_promote(actor_roles: list[str], actor_id: str, matter: Matter) -> bool:
    """Human gate: app_admin, matter owner, or lawyer+ with matter access (caller checked view).

    Partner theatre removed — anyone who can view the matter (User/Group) and is lawyer+
    may Approve/Reject. Fail-closed for roles below lawyer.
    """
    from donna_api.security import has_at_least

    if has_at_least(actor_roles, "app_admin"):
        return True
    if matter.owner_id and matter.owner_id == actor_id:
        return True
    # Matter visibility is enforced by the router (_get_matter / User+Group shares).
    return bool(has_at_least(actor_roles, "lawyer"))


def _resolve_source_preview(
    db: Session,
    *,
    matter_id: str,
    source_kind: str,
    source_file_id: str | None,
    source_output_id: str | None,
    preview: str,
) -> str:
    kind = (source_kind or "knowledge").strip().lower()
    if kind not in SOURCE_KINDS:
        raise PromoteError("invalid source_kind", status_code=400)
    if kind == "file":
        if not source_file_id:
            raise PromoteError("source_file_id required for file promote", status_code=400)
        f = db.get(File, source_file_id)
        if f is None or f.matter_id != matter_id or f.deleted_at is not None:
            raise PromoteError("source file not found on this matter", status_code=404)
        base = preview or f"Matter file: {f.filename} ({f.mime or 'unknown'}, {f.byte_size} bytes)"
        return scrub_text(base)
    if kind == "output":
        if not source_output_id:
            raise PromoteError("source_output_id required for output promote", status_code=400)
        o = db.get(Output, source_output_id)
        if o is None or o.matter_id != matter_id:
            raise PromoteError("source output not found on this matter", status_code=404)
        base = preview or (o.text_body or o.filename or "Matter output")
        return scrub_text(base, max_len=_MAX_BODY)
    # knowledge / derived
    if not (preview or "").strip():
        raise PromoteError("scrub_preview required for knowledge promote", status_code=400)
    return scrub_text(preview, max_len=_MAX_BODY)


def propose_promote(
    db: Session,
    *,
    matter: Matter,
    org_id: str,
    proposed_by: str,
    title: str,
    collection_key: str = "precedents",
    source_kind: str = "knowledge",
    source_file_id: str | None = None,
    source_output_id: str | None = None,
    journal_run_id: str | None = None,
    scrub_preview: str = "",
) -> PromoteProposal:
    """Create a proposed promote. Does not write Library items (human gate required)."""
    title_clean = (title or "").strip()
    if not title_clean:
        raise PromoteError("title required", status_code=400)
    key = (collection_key or "precedents").strip().lower() or "precedents"
    if get_collection_by_key(db, org_id, key) is None:
        raise PromoteError("unknown collection_key", status_code=400)
    preview = _resolve_source_preview(
        db,
        matter_id=matter.id,
        source_kind=source_kind,
        source_file_id=source_file_id,
        source_output_id=source_output_id,
        preview=scrub_preview,
    )
    row = PromoteProposal(
        org_id=org_id,
        matter_id=matter.id,
        status=STATUS_PROPOSED,
        title=title_clean[:300],
        collection_key=key[:64],
        source_kind=(source_kind or "knowledge").strip().lower()[:32],
        source_file_id=source_file_id,
        source_output_id=source_output_id,
        journal_run_id=journal_run_id,
        scrub_preview=preview,
        proposed_by=proposed_by,
    )
    db.add(row)
    db.flush()
    return row


def approve_promote(
    db: Session,
    proposal: PromoteProposal,
    *,
    matter: Matter,
    actor_id: str,
    actor_roles: list[str],
    review_note: str = "",
) -> PromoteProposal:
    """Human Approve & publish → land firm-only LibraryItem. Never sets rag_indexed. Fail-closed.

    L2: Library copy must not link to the Matter (source_matter_id / source_file_id stay null)
    and must not carry Matter metadata from the source matter.
    """
    if proposal.status not in _APPROVABLE:
        raise PromoteError(
            f"cannot approve proposal in status {proposal.status}", status_code=400
        )
    if not can_approve_promote(actor_roles, actor_id, matter):
        raise PromoteError(
            "matter access required to approve promote", status_code=403
        )
    coll = get_collection_by_key(db, proposal.org_id, proposal.collection_key)
    if coll is None:
        raise PromoteError("target collection missing", status_code=400)

    body = scrub_text(proposal.scrub_preview or "", max_len=_MAX_BODY)
    # L2: firm copy only — no Matter FK/link and no Matter metadata on the Library item.
    # Proposal journal retains matter_id for audit; the published shelf row must not.
    item = LibraryItem(
        org_id=proposal.org_id,
        collection_id=coll.id,
        title=proposal.title[:300],
        summary=body[:800],
        body_text=body,
        source_matter_id=None,
        source_file_id=None,
        source_kind=proposal.source_kind,
        proposal_id=proposal.id,
        created_by=proposal.proposed_by,
        approved_by=actor_id,
        rag_indexed=False,  # T2: never silent bleed into firm RAG
    )
    db.add(item)
    db.flush()

    now = datetime.now(timezone.utc)
    proposal.status = STATUS_APPROVED
    proposal.reviewed_by = actor_id
    proposal.review_note = scrub_text(review_note or "", max_len=400)
    proposal.library_item_id = item.id
    proposal.reviewed_at = now
    proposal.updated_at = now
    db.flush()
    return proposal


def reject_promote(
    db: Session,
    proposal: PromoteProposal,
    *,
    matter: Matter,
    actor_id: str,
    actor_roles: list[str],
    review_note: str = "",
) -> PromoteProposal:
    if proposal.status not in _APPROVABLE:
        raise PromoteError(
            f"cannot reject proposal in status {proposal.status}", status_code=400
        )
    if not can_approve_promote(actor_roles, actor_id, matter):
        raise PromoteError(
            "matter access required to reject promote", status_code=403
        )
    now = datetime.now(timezone.utc)
    proposal.status = STATUS_REJECTED
    proposal.reviewed_by = actor_id
    proposal.review_note = scrub_text(review_note or "Rejected", max_len=400)
    proposal.reviewed_at = now
    proposal.updated_at = now
    db.flush()
    return proposal


def cancel_promote(
    db: Session,
    proposal: PromoteProposal,
    *,
    actor_id: str,
    reason: str = "",
    allow: bool = False,
) -> PromoteProposal:
    """Proposer (or router-authorized gate holder with allow=True) can cancel while proposed."""
    if proposal.status in _TERMINAL:
        raise PromoteError(
            f"cannot cancel proposal in status {proposal.status}", status_code=400
        )
    if proposal.proposed_by != actor_id and not allow:
        raise PromoteError("only proposer can cancel", status_code=403)
    now = datetime.now(timezone.utc)
    proposal.status = STATUS_CANCELLED
    proposal.reviewed_by = actor_id
    proposal.review_note = scrub_text(reason or "Cancelled", max_len=400)
    proposal.reviewed_at = now
    proposal.updated_at = now
    db.flush()
    return proposal


def get_proposal(db: Session, proposal_id: str) -> PromoteProposal | None:
    return db.get(PromoteProposal, proposal_id)


def list_proposals(
    db: Session,
    *,
    org_id: str,
    matter_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[PromoteProposal]:
    q = db.query(PromoteProposal).filter(PromoteProposal.org_id == org_id)
    if matter_id:
        q = q.filter(PromoteProposal.matter_id == matter_id)
    if status:
        if status not in PROPOSAL_STATUSES:
            raise PromoteError("invalid status filter", status_code=400)
        q = q.filter(PromoteProposal.status == status)
    return q.order_by(PromoteProposal.created_at.desc()).limit(max(1, min(limit, 200))).all()


def list_library_items(
    db: Session,
    *,
    org_id: str,
    collection_key: str | None = None,
    limit: int = 100,
) -> list[tuple[LibraryItem, LibraryCollection]]:
    ensure_default_collections(db, org_id)
    q = (
        db.query(LibraryItem, LibraryCollection)
        .join(LibraryCollection, LibraryCollection.id == LibraryItem.collection_id)
        .filter(LibraryItem.org_id == org_id)
    )
    if collection_key:
        q = q.filter(LibraryCollection.key == collection_key)
    rows = q.order_by(LibraryItem.created_at.desc()).limit(max(1, min(limit, 200))).all()
    return list(rows)


def proposal_out(
    proposal: PromoteProposal,
    *,
    can_approve: bool = False,
    include_preview: bool = True,
) -> dict:
    """Ids/status (+ optional scrub preview). Never secrets / vault bytes / API keys."""
    out: dict = {
        "id": proposal.id,
        "org_id": proposal.org_id,
        "matter_id": proposal.matter_id,
        "status": proposal.status,
        "title": proposal.title,
        "collection_key": proposal.collection_key,
        "source_kind": proposal.source_kind,
        "source_file_id": proposal.source_file_id,
        "source_output_id": proposal.source_output_id,
        "journal_run_id": proposal.journal_run_id,
        "proposed_by": proposal.proposed_by,
        "reviewed_by": proposal.reviewed_by or "",
        "review_note": proposal.review_note or "",
        "library_item_id": proposal.library_item_id,
        "can_approve": bool(can_approve),
        "in_libraries": proposal.status == STATUS_APPROVED and bool(proposal.library_item_id),
        "created_at": proposal.created_at.isoformat() if proposal.created_at else "",
        "updated_at": proposal.updated_at.isoformat() if proposal.updated_at else "",
        "reviewed_at": proposal.reviewed_at.isoformat() if proposal.reviewed_at else "",
    }
    if include_preview:
        out["scrub_preview"] = proposal.scrub_preview or ""
    return out


def collection_out(c: LibraryCollection) -> dict:
    return {
        "id": c.id,
        "org_id": c.org_id,
        "key": c.key,
        "name": c.name,
        "description": c.description or "",
        "created_at": c.created_at.isoformat() if c.created_at else "",
    }


def item_out(item: LibraryItem, collection: LibraryCollection | None = None) -> dict:
    """API shape for a Library item. Promote firm copies expose null Matter linkage fields."""
    return {
        "id": item.id,
        "org_id": item.org_id,
        "collection_id": item.collection_id,
        "collection_key": collection.key if collection else "",
        "collection_name": collection.name if collection else "",
        "title": item.title,
        "summary": item.summary or "",
        "object_key": item.object_key or "",
        "object_bucket": item.object_bucket or "",
        "filename": item.filename or "",
        "mime": item.mime or "",
        "byte_size": int(item.byte_size or 0),
        # L2: firm shelf rows must not carry Matter FK/link metadata (null when unset).
        "source_matter_id": item.source_matter_id or None,
        "source_file_id": item.source_file_id or None,
        "source_kind": item.source_kind,
        "proposal_id": item.proposal_id,
        "created_by": item.created_by,
        "approved_by": item.approved_by,
        "rag_indexed": bool(item.rag_indexed),
        "created_at": item.created_at.isoformat() if item.created_at else "",
    }
