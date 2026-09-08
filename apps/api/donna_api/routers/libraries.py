"""Libraries CRUD + governed promote-to-library API (cw-5 / B6) + L3 upload/browse.

Libraries shelves are local org knowledge (not matter vault). Promote stays human-gated.
L3: direct multipart upload lands bytes in the L1 Library object store (not Matter vault);
browse lists/views shelf files. Firm uploads keep L2 rules (no Matter link on items).
Local-only; no vault upload; no cloud DMS; no firm RAG auto-index.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, File as FileUpload, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.library_store import persist_library_item_bytes, read_library_item_bytes, store_configured
from donna_api.models import LibraryCollection, LibraryItem
from donna_api.s3store import ObjectStoreError
from donna_shared.egress import EgressDenied
from donna_api.promote import (
    PromoteError,
    approve_promote,
    can_approve_promote,
    cancel_promote,
    collection_out,
    ensure_default_collections,
    get_proposal,
    item_out,
    list_library_items,
    list_proposals,
    proposal_out,
    propose_promote,
    reject_promote,
    scrub_text,
)
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["libraries"])


class ProposeIn(BaseModel):
    title: str
    collection_key: str = "precedents"
    source_kind: str = "knowledge"  # file | knowledge | output
    source_file_id: str | None = None
    source_output_id: str | None = None
    journal_run_id: str | None = None
    scrub_preview: str = ""


class ReviewIn(BaseModel):
    review_note: str = ""


class CancelIn(BaseModel):
    reason: str = ""


def _raise(exc: PromoteError) -> None:
    raise HTTPException(status_code=int(exc.status_code or 400), detail=str(exc)) from exc


def _require_propose(db: Session, actor: Actor, matter) -> None:
    if not actor.has("lawyer"):
        raise HTTPException(status_code=403, detail="lawyers and above can propose promote")
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot propose promote on this matter")


def _require_proposal(db: Session, actor: Actor, proposal_id: str):
    row = get_proposal(db, proposal_id)
    if row is None or (row.org_id and row.org_id != actor.org_id and not actor.has("app_admin")):
        raise HTTPException(status_code=404, detail="proposal not found")
    matter = _get_matter(db, actor, row.matter_id)
    return row, matter


@router.get("/libraries/collections")
def list_collections(
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    rows = ensure_default_collections(db, actor.org_id)
    db.commit()
    return {"collections": [collection_out(c) for c in rows]}


@router.get("/libraries/items")
def list_items(
    collection_key: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    rows = list_library_items(db, org_id=actor.org_id, collection_key=collection_key)
    db.commit()  # persist ensure_default_collections if first visit
    return {
        "items": [item_out(item, coll) for item, coll in rows],
        # Honest: items are shelf entries only — rag_indexed stays false (no firm RAG bleed).
        "firm_rag": "opt-in-later",
    }


class CollectionIn(BaseModel):
    name: str
    description: str = ""
    key: str | None = None


class CollectionPatch(BaseModel):
    name: str | None = None
    description: str | None = None


class ItemIn(BaseModel):
    title: str
    body: str = ""


def _require_lawyer(actor: Actor) -> None:
    if not actor.has("lawyer"):
        raise HTTPException(status_code=403, detail="lawyers and above can manage libraries")


def _slug_key(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return (key or "library")[:64]


def _unique_key(db: Session, org_id: str, base: str) -> str:
    key = (base or "library")[:64]
    n = 2
    while (
        db.query(LibraryCollection)
        .filter(LibraryCollection.org_id == org_id, LibraryCollection.key == key)
        .first()
        is not None
    ):
        suffix = f"-{n}"
        key = f"{base[: max(1, 64 - len(suffix))]}{suffix}"
        n += 1
    return key


def _get_org_collection(db: Session, actor: Actor, key: str) -> LibraryCollection:
    ensure_default_collections(db, actor.org_id)
    row = (
        db.query(LibraryCollection)
        .filter(LibraryCollection.org_id == actor.org_id, LibraryCollection.key == key)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="library not found")
    return row


@router.post("/libraries/collections")
def create_collection(
    body: CollectionIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Create an org library shelf (local-only; not a matter vault)."""
    _require_lawyer(actor)
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name required")
    ensure_default_collections(db, actor.org_id)
    base = _slug_key(body.key or name)
    key = _unique_key(db, actor.org_id, base)
    row = LibraryCollection(
        org_id=actor.org_id,
        key=key,
        name=name[:200],
        description=(body.description or "").strip(),
    )
    db.add(row)
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.collection.create",
        "library_collection",
        row.id,
        detail=f"key={key}",
    )
    db.commit()
    db.refresh(row)
    return {"collection": collection_out(row)}


@router.patch("/libraries/collections/{key}")
def patch_collection(
    key: str,
    body: CollectionPatch,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    _require_lawyer(actor)
    row = _get_org_collection(db, actor, key)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="name required")
        row.name = name[:200]
    if body.description is not None:
        row.description = body.description.strip()
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.collection.patch",
        "library_collection",
        row.id,
        detail=f"key={key}",
    )
    db.commit()
    db.refresh(row)
    return {"collection": collection_out(row)}


@router.delete("/libraries/collections/{key}")
def delete_collection(
    key: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    _require_lawyer(actor)
    row = _get_org_collection(db, actor, key)
    items = (
        db.query(LibraryItem)
        .filter(LibraryItem.org_id == actor.org_id, LibraryItem.collection_id == row.id)
        .all()
    )
    for it in items:
        db.delete(it)
    db.delete(row)
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.collection.delete",
        "library_collection",
        row.id,
        detail=f"key={key};items={len(items)}",
    )
    db.commit()
    return {"ok": True, "deleted_key": key, "deleted_items": len(items)}


@router.post("/libraries/collections/{key}/items")
def create_item(
    key: str,
    body: ItemIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """Publish a text shelf entry into a library (local; rag_indexed=false).

    L1: item body bytes are written to the Library object store (s3.library_*),
    never into the Matter vault prefix/paths.

    Compat-only: Libraries UI no longer exposes text publish (files-only upload).
    Prefer POST /libraries/collections/{key}/files. Keep this path for existing
    clients/tests until a later removal.
    """
    _require_lawyer(actor)
    coll = _get_org_collection(db, actor, key)
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title required")
    cleaned = scrub_text(body.body or "", max_len=20000)
    item = LibraryItem(
        org_id=actor.org_id,
        collection_id=coll.id,
        title=title[:300],
        summary=cleaned[:800],
        body_text=cleaned,
        # L2 firm-only: text publish also has no Matter link
        source_matter_id=None,
        source_file_id=None,
        source_kind="knowledge",
        created_by=actor.id,
        approved_by=actor.id,
        rag_indexed=False,
    )
    db.add(item)
    db.flush()
    if cleaned:
        try:
            persist_library_item_bytes(
                db,
                config,
                item,
                cleaned.encode("utf-8"),
                mime="text/plain; charset=utf-8",
                filename="body.txt",
            )
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ObjectStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.item.create",
        "library_item",
        item.id,
        detail=f"collection={key};object_bucket={item.object_bucket or ''}",
    )
    db.commit()
    db.refresh(item)
    return {"item": item_out(item, coll)}



@router.post("/libraries/collections/{key}/files")
async def upload_library_file(
    key: str,
    upload: UploadFile = FileUpload(...),
    title: str | None = Form(default=None),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """L3: Direct file upload into a Library (bytes → L1 library store, not Matter vault).

    Firm-wide (L2): source_matter_id / source_file_id stay null — no Matter link on the shelf row.
    """
    _require_lawyer(actor)
    coll = _get_org_collection(db, actor, key)
    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    fname = (upload.filename or "upload").replace("/", "_").replace("\\", "_").strip() or "upload"
    mime = (upload.content_type or "application/octet-stream").strip() or "application/octet-stream"
    display = (title or "").strip() or fname
    body_text = ""
    summary = f"{fname} ({mime}, {len(data)} bytes)"
    if mime.startswith("text/") or fname.lower().endswith((".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm")):
        try:
            body_text = scrub_text(data.decode("utf-8", errors="replace"), max_len=20000)
            summary = body_text[:800] if body_text else summary
        except Exception:
            body_text = ""
    item = LibraryItem(
        org_id=actor.org_id,
        collection_id=coll.id,
        title=display[:300],
        summary=summary[:800],
        body_text=body_text,
        # L2 firm-only: never link Matter on direct Library uploads
        source_matter_id=None,
        source_file_id=None,
        source_kind="upload",
        created_by=actor.id,
        approved_by=actor.id,
        rag_indexed=False,
        filename=fname[:400],
        mime=mime[:200],
        byte_size=len(data),
    )
    db.add(item)
    db.flush()
    if not store_configured(config):
        # Without an object-store endpoint, text shelf still works; binary needs the library store.
        if not body_text:
            raise HTTPException(
                status_code=503,
                detail="library object store is not configured; cannot store binary upload",
            )
    else:
        try:
            persist_library_item_bytes(
                db,
                config,
                item,
                data,
                mime=mime,
                filename=fname,
            )
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ObjectStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.file.upload",
        "library_item",
        item.id,
        detail=f"collection={key};filename={fname};object_bucket={item.object_bucket or ''};object_key={item.object_key or ''}",
    )
    db.commit()
    db.refresh(item)
    return {"item": item_out(item, coll)}


@router.get("/libraries/collections/{key}/files")
def list_library_files(
    key: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """L3: Browse files inside a Library (same shelf rows as /libraries/items?collection_key=)."""
    _get_org_collection(db, actor, key)
    rows = list_library_items(db, org_id=actor.org_id, collection_key=key)
    db.commit()
    return {
        "files": [item_out(item, coll) for item, coll in rows],
        "collection_key": key,
        "firm_rag": "opt-in-later",
    }


@router.get("/libraries/items/{item_id}/content")
def library_item_content(
    item_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
):
    """L3: Read Library item bytes from the library store (or body_text fallback). Not Matter vault."""
    item = db.get(LibraryItem, item_id)
    if item is None or item.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="item not found")
    data: bytes | None = None
    if (item.object_key or "").strip():
        try:
            data = read_library_item_bytes(db, config, item)
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ObjectStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    if data is None and (item.body_text or "").strip():
        data = (item.body_text or "").encode("utf-8")
    if data is None:
        raise HTTPException(status_code=404, detail="no content for item")
    mime = (item.mime or "application/octet-stream").split(";")[0].strip() or "application/octet-stream"
    headers = {}
    if item.filename:
        headers["Content-Disposition"] = f'attachment; filename="{item.filename}"'
    return Response(content=data, media_type=mime, headers=headers)


@router.get("/libraries/items/{item_id}")
def get_item(
    item_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    item = db.get(LibraryItem, item_id)
    if item is None or item.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="item not found")
    coll = db.get(LibraryCollection, item.collection_id)
    out = item_out(item, coll)
    out["body_text"] = item.body_text or ""
    return {"item": out}


@router.delete("/libraries/items/{item_id}")
def delete_item(
    item_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    _require_lawyer(actor)
    item = db.get(LibraryItem, item_id)
    if item is None or item.org_id != actor.org_id:
        raise HTTPException(status_code=404, detail="item not found")
    db.delete(item)
    audit(
        db,
        actor.id,
        actor.org_id,
        "library.item.delete",
        "library_item",
        item_id,
        detail="",
    )
    db.commit()
    return {"ok": True, "deleted_id": item_id}


@router.get("/libraries/proposals")
def list_org_proposals(
    matter_id: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Audit/journal of promote proposals (ids/status + scrub preview). No secrets."""
    matter = None
    if matter_id:
        matter = _get_matter(db, actor, matter_id)
    elif not actor.has("app_admin"):
        raise HTTPException(status_code=400, detail="matter_id required")
    try:
        rows = list_proposals(db, org_id=actor.org_id, matter_id=matter_id, status=status)
    except PromoteError as exc:
        _raise(exc)
    out = []
    for r in rows:
        if matter is not None:
            can = can_approve_promote(actor.roles, actor.id, matter)
        else:
            # app_admin org-wide list
            can = True
        out.append(proposal_out(r, can_approve=can))
    return {"proposals": out}


@router.post("/matters/{matter_id}/promote")
def propose_matter_promote(
    matter_id: str,
    body: ProposeIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """T1: Explicit Propose promote from matter context. Does not land in Libraries."""
    matter = _get_matter(db, actor, matter_id)
    _require_propose(db, actor, matter)
    try:
        row = propose_promote(
            db,
            matter=matter,
            org_id=actor.org_id,
            proposed_by=actor.id,
            title=body.title,
            collection_key=body.collection_key,
            source_kind=body.source_kind,
            source_file_id=body.source_file_id,
            source_output_id=body.source_output_id,
            journal_run_id=body.journal_run_id,
            scrub_preview=body.scrub_preview,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(
        db,
        actor.id,
        actor.org_id,
        "promote.propose",
        "promote_proposal",
        row.id,
        detail=f"status={row.status};collection={row.collection_key}",
    )
    db.commit()
    db.refresh(row)
    return {
        "proposal": proposal_out(
            row, can_approve=can_approve_promote(actor.roles, actor.id, matter)
        )
    }


@router.get("/promote/{proposal_id}")
def get_promote_proposal(
    proposal_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    return {
        "proposal": proposal_out(
            row, can_approve=can_approve_promote(actor.roles, actor.id, matter)
        )
    }


@router.post("/promote/{proposal_id}/approve")
def approve_promote_proposal(
    proposal_id: str,
    body: ReviewIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    """T1/T3: Human Approve & publish — only then lands in Libraries (T2, rag_indexed=false).

    L1: landed LibraryItem body bytes go to the Library store (not Matter vault).
    Promote Matter-unlink remains L2 — this only places new Library writes.
    """
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or ReviewIn()
    try:
        row = approve_promote(
            db,
            row,
            matter=matter,
            actor_id=actor.id,
            actor_roles=actor.roles,
            review_note=body.review_note,
        )
    except PromoteError as exc:
        _raise(exc)
    if row.library_item_id:
        item = db.get(LibraryItem, row.library_item_id)
        if item is not None and (item.body_text or "").strip():
            try:
                persist_library_item_bytes(
                    db,
                    config,
                    item,
                    (item.body_text or "").encode("utf-8"),
                    mime="text/plain; charset=utf-8",
                    filename="body.txt",
                )
            except EgressDenied as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except ObjectStoreError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
    audit(
        db,
        actor.id,
        actor.org_id,
        "promote.approve",
        "promote_proposal",
        row.id,
        detail=f"library_item_id={row.library_item_id or ''}",
    )
    db.commit()
    db.refresh(row)
    return {
        "proposal": proposal_out(
            row, can_approve=False
        )
    }


@router.post("/promote/{proposal_id}/reject")
def reject_promote_proposal(
    proposal_id: str,
    body: ReviewIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or ReviewIn()
    try:
        row = reject_promote(
            db,
            row,
            matter=matter,
            actor_id=actor.id,
            actor_roles=actor.roles,
            review_note=body.review_note,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "promote.reject", "promote_proposal", row.id)
    db.commit()
    db.refresh(row)
    return {"proposal": proposal_out(row, can_approve=False)}


@router.post("/promote/{proposal_id}/cancel")
def cancel_promote_proposal(
    proposal_id: str,
    body: CancelIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    row, matter = _require_proposal(db, actor, proposal_id)
    body = body or CancelIn()
    gate = can_approve_promote(actor.roles, actor.id, matter)
    if row.proposed_by != actor.id and not gate:
        raise HTTPException(status_code=403, detail="cannot cancel this proposal")
    try:
        row = cancel_promote(
            db,
            row,
            actor_id=actor.id,
            reason=body.reason,
            allow=gate and row.proposed_by != actor.id,
        )
    except PromoteError as exc:
        _raise(exc)
    audit(db, actor.id, actor.org_id, "promote.cancel", "promote_proposal", row.id)
    db.commit()
    db.refresh(row)
    return {"proposal": proposal_out(row, can_approve=False)}
