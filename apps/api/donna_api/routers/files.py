from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File as FileUpload, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_shared.egress import EgressDenied
from donna_api.models import Chunk, File, ObjectStoreConfig
from donna_api.citations import resolve_span
from donna_api.ingest import docling_status, ingest_bytes
from donna_api.retrieval.fts import index_chunk_text
from donna_api.retrieve import maybe_index_vectors
from donna_api.routers.matters import _can_edit, _get_matter
from donna_api.s3store import ObjectStoreError, get_bytes, put_bytes, signed_get, target_from_row

router = APIRouter(tags=["vault"])



@router.post("/matters/{matter_id}/files")
async def upload_file(
    matter_id: str,
    upload: UploadFile = FileUpload(...),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot upload to this matter")
    data = await upload.read()
    digest = hashlib.sha256(data).hexdigest()
    existing = (
        db.query(File)
        .filter(
            File.org_id == actor.org_id,
            File.matter_id == matter.id,
            File.content_hash == digest,
            File.deleted_at.is_(None),
        )
        .first()
    )
    if existing:
        return {"file": {"id": existing.id, "filename": existing.filename, "deduped": True}}
    store = (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == actor.org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )
    target = target_from_row(store, config)
    key = f"{matter.id}/{digest[:16]}-{uuid.uuid4().hex[:8]}-{upload.filename}"
    try:
        object_key = put_bytes(target, config, key, data, upload.content_type or "application/octet-stream")
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ObjectStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    rec = File(
        org_id=actor.org_id,
        matter_id=matter.id,
        filename=upload.filename or "upload",
        mime=upload.content_type or "application/octet-stream",
        byte_size=len(data),
        content_hash=digest,
        object_key=object_key,
        created_by=actor.id,
    )
    db.add(rec)
    db.flush()
    ingested = ingest_bytes(rec.filename, rec.mime, data)
    stored: list[Chunk] = []
    for i, piece in enumerate(ingested.chunks):
        body = piece.text or ""
        if not body.strip():
            continue
        ch = Chunk(
            file_id=rec.id,
            matter_id=matter.id,
            ordinal=i,
            locator=piece.locator,
            text=body,
            tsv=index_chunk_text(body),
            char_start=piece.char_start,
            char_end=piece.char_end,
        )
        db.add(ch)
        stored.append(ch)
    db.flush()
    maybe_index_vectors(db, config, stored, filename=rec.filename)
    rec.ingested_at = datetime.now(timezone.utc)
    audit(
        db,
        actor.id,
        actor.org_id,
        "file.upload",
        "file",
        rec.id,
        f"{rec.filename} engine={ingested.engine}",
    )
    db.commit()
    return {
        "file": {
            "id": rec.id,
            "filename": rec.filename,
            "byte_size": rec.byte_size,
            "deduped": False,
            "ingested": True,
            "chunk_count": len(stored),
            "ingest_engine": ingested.engine,
            "ingest_detail": ingested.detail,
        }
    }


@router.get("/matters/{matter_id}/files")
def list_files(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    files = db.query(File).filter(File.matter_id == matter_id, File.deleted_at.is_(None)).all()
    return {
        "files": [
            {"id": f.id, "filename": f.filename, "byte_size": f.byte_size, "mime": f.mime} for f in files
        ]
    }


@router.get("/files/{file_id}")
def file_meta(file_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    f = db.get(File, file_id)
    if f is None or f.deleted_at is not None:
        raise HTTPException(status_code=404, detail="file not found")
    _get_matter(db, actor, f.matter_id)
    return {"file": {"id": f.id, "filename": f.filename, "byte_size": f.byte_size, "mime": f.mime}}


@router.get("/files/{file_id}/download")
def download(
    file_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    f = db.get(File, file_id)
    if f is None or f.deleted_at is not None:
        raise HTTPException(status_code=404, detail="file not found")
    _get_matter(db, actor, f.matter_id)
    store = (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == actor.org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )
    target = target_from_row(store, config)
    try:
        url = signed_get(target, config, f.object_key)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ObjectStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"url": url, "filename": f.filename, "expires_s": 300}




@router.get("/files/{file_id}/bytes")
def file_bytes(
    file_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> Response:
    """Raw vault bytes for Preview/Fill (session-auth). Not a client vault path hack."""
    f = db.get(File, file_id)
    if f is None or f.deleted_at is not None:
        raise HTTPException(status_code=404, detail="file not found")
    _get_matter(db, actor, f.matter_id)
    store = (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == actor.org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )
    target = target_from_row(store, config)
    try:
        data = get_bytes(target, config, f.object_key)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ObjectStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    mime = (f.mime or "application/octet-stream").split(";")[0].strip() or "application/octet-stream"
    headers = {}
    if f.filename:
        safe = (f.filename or "file").replace('"', "").replace("\\", "_")
        headers["Content-Disposition"] = f'inline; filename="{safe}"'
    return Response(content=data, media_type=mime, headers=headers)

@router.get("/files/{file_id}/content")
def file_content(
    file_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    f = db.get(File, file_id)
    if f is None or f.deleted_at is not None:
        raise HTTPException(status_code=404, detail="file not found")
    _get_matter(db, actor, f.matter_id)
    store = (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == actor.org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )
    target = target_from_row(store, config)
    try:
        data = get_bytes(target, config, f.object_key)
    except EgressDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ObjectStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    chunks = db.query(Chunk).filter(Chunk.file_id == f.id).order_by(Chunk.ordinal).all()
    preview = "\n\n".join(c.text for c in chunks[:8]) if chunks else data[:8000].decode("utf-8", errors="replace")
    return {
        "filename": f.filename,
        "content": preview,
        "file_id": f.id,
        "chunks": [
            {
                "id": c.id,
                "ordinal": c.ordinal,
                "locator": c.locator,
                "start": getattr(c, "char_start", None),
                "end": getattr(c, "char_end", None),
            }
            for c in chunks
        ],
    }


@router.get("/files/{file_id}/span")
def file_span(
    file_id: str,
    chunk_id: str | None = None,
    ordinal: int | None = None,
    locator: str | None = None,
    start: int | None = None,
    end: int | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Return a citation pin span from Postgres vault chunks. No object-store fetch."""
    f = db.get(File, file_id)
    if f is None or f.deleted_at is not None:
        raise HTTPException(status_code=404, detail="file not found")
    _get_matter(db, actor, f.matter_id)
    payload = resolve_span(
        db,
        file_id=f.id,
        matter_id=f.matter_id,
        chunk_id=chunk_id,
        ordinal=ordinal,
        locator=locator,
        start=start,
        end=end,
    )
    if payload is None:
        raise HTTPException(status_code=404, detail="file not found")
    return payload


@router.get("/ingest/status")
def ingest_status(actor: Actor = Depends(get_actor)) -> dict:
    """Local Docling/legacy ingest capability. Auth required; no network probe."""
    _ = actor
    st = docling_status()
    return {
        "local_only": True,
        "docling": st,
        "fallback": "legacy",
        "vector": "qdrant-when-configured",
        "stores": ["postgres_chunks", "qdrant_optional"],
    }


@router.delete("/files/{file_id}")
def soft_delete(file_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    f = db.get(File, file_id)
    if f is None:
        raise HTTPException(status_code=404, detail="file not found")
    matter = _get_matter(db, actor, f.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot delete")
    f.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}
