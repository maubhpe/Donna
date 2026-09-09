from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.citations import pin_from_citation
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.docx_export import DOCX_MIME, build_docx, docx_filename
from donna_api.office_produce import normalize_kind, produce_office
from donna_api.models import AgentRun, Citation, Conversation, Message, ObjectStoreConfig, Output
from donna_api.routers.matters import _can_edit, _get_matter
from donna_api.s3store import ObjectStoreError, get_bytes, put_bytes, target_from_row
from donna_shared.egress import EgressDenied

router = APIRouter(tags=["outputs"])


class OutputIn(BaseModel):
    filename: str = "note.md"
    content: str = ""
    mime: str = "text/markdown"


class ExportIn(BaseModel):
    mode: str = "output"
    output_id: str | None = None
    message_id: str | None = None
    conversation_id: str | None = None
    run_id: str | None = None
    title: str = ""


def _attachment(filename: str) -> str:
    safe = (filename or "download").replace('"', "").replace(chr(92), "_")
    return 'attachment; filename="' + safe + '"; filename*=UTF-8' + chr(39)*2 + quote(safe)


def _store_target(db: Session, org_id: str, config: dict):
    store = (
        db.query(ObjectStoreConfig)
        .filter(ObjectStoreConfig.org_id == org_id, ObjectStoreConfig.is_active.is_(True))
        .first()
    )
    return target_from_row(store, config)


def _put_output_bytes(
    db: Session,
    actor: Actor,
    config: dict,
    rec: Output,
    data: bytes,
    filename: str,
    mime: str = DOCX_MIME,
) -> str:
    target = _store_target(db, actor.org_id, config)
    key = f"{rec.matter_id}/outputs/{rec.id}/{filename}"
    use_mime = mime or DOCX_MIME
    try:
        object_key = put_bytes(target, config, key, data, use_mime)
    except EgressDenied:
        raise
    except ObjectStoreError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    rec.object_key = object_key
    rec.byte_size = len(data)
    rec.mime = use_mime
    rec.filename = filename
    return object_key


def _file_response(data: bytes, filename: str, mime: str) -> Response:
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": _attachment(filename), "X-Content-Type-Options": "nosniff"},
    )


def _pins_for_message(db: Session, message_id: str) -> list[dict]:
    cites = db.query(Citation).filter(Citation.message_id == message_id).all()
    return [pin_from_citation(c) for c in cites]


def _latest_assistant(db: Session, matter_id: str, conversation_id: str | None = None) -> Message | None:
    convo = None
    if conversation_id:
        convo = db.get(Conversation, conversation_id)
        if convo is None or convo.matter_id != matter_id:
            return None
    else:
        convo = (
            db.query(Conversation)
            .filter(Conversation.matter_id == matter_id)
            .order_by(Conversation.created_at.desc())
            .first()
        )
    if convo is None:
        return None
    return (
        db.query(Message)
        .filter(Message.conversation_id == convo.id, Message.role == "assistant")
        .order_by(Message.created_at.desc())
        .first()
    )


def _run_payload(run: AgentRun) -> tuple[str, list[dict]]:
    raw = run.result_json or run.summary or ""
    try:
        data = json.loads(raw) if raw.strip().startswith("{") else None
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        text = str(data.get("text") or data.get("content") or data.get("summary") or "")
        pins = data.get("citations") or data.get("pins") or []
        if not isinstance(pins, list):
            pins = []
        return text, [p for p in pins if isinstance(p, dict)]
    return raw, []


def resolve_export(
    db: Session,
    matter_id: str,
    *,
    mode: str = "output",
    output_id: str | None = None,
    message_id: str | None = None,
    conversation_id: str | None = None,
    run_id: str | None = None,
    title: str = "",
) -> tuple[Output | None, str, str, list[dict]]:
    """Return (existing_output or None, title, body, pins)."""
    mode = (mode or "output").strip().lower()
    if mode not in {"output", "answer", "run"}:
        raise HTTPException(status_code=400, detail="mode must be output, answer, or run")
    if mode == "output":
        row = None
        if output_id:
            row = db.get(Output, output_id)
        else:
            row = (
                db.query(Output)
                .filter(Output.matter_id == matter_id)
                .order_by(Output.created_at.desc())
                .first()
            )
        if row is None or row.matter_id != matter_id:
            raise HTTPException(status_code=404, detail="output not found")
        msg = _latest_assistant(db, matter_id, conversation_id)
        pins = _pins_for_message(db, msg.id) if msg is not None else []
        heading = title or row.filename or "Donna deliverable"
        return row, heading, row.text_body or "", pins
    if mode == "run":
        if not run_id:
            run = (
                db.query(AgentRun)
                .filter(AgentRun.matter_id == matter_id)
                .order_by(AgentRun.created_at.desc())
                .first()
            )
        else:
            run = db.get(AgentRun, run_id)
        if run is None or run.matter_id != matter_id:
            raise HTTPException(status_code=404, detail="run not found")
        text, pins = _run_payload(run)
        if not text.strip():
            text = run.summary or ""
        heading = title or (run.summary or "Specialist write")
        return None, heading, text, pins
    # answer
    msg = None
    if message_id:
        msg = db.get(Message, message_id)
        if msg is None:
            raise HTTPException(status_code=404, detail="message not found")
        convo = db.get(Conversation, msg.conversation_id)
        if convo is None or convo.matter_id != matter_id:
            raise HTTPException(status_code=404, detail="message not found")
    else:
        msg = _latest_assistant(db, matter_id, conversation_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="answer not found")
    pins = _pins_for_message(db, msg.id)
    heading = title or "Cited answer"
    return None, heading, msg.content or "", pins


def _ensure_output(db: Session, actor: Actor, matter_id: str, rec: Output | None, filename: str, body: str) -> Output:
    if rec is not None:
        return rec
    rec = Output(
        matter_id=matter_id,
        filename=filename,
        mime=DOCX_MIME,
        text_body=body or "",
        byte_size=0,
        created_by=actor.id,
        object_key="",
    )
    db.add(rec)
    db.flush()
    return rec


def build_and_store(
    db: Session,
    actor: Actor,
    config: dict,
    matter_id: str,
    *,
    mode: str = "output",
    output_id: str | None = None,
    message_id: str | None = None,
    conversation_id: str | None = None,
    run_id: str | None = None,
    title: str = "",
) -> tuple[Output, bytes, str]:
    rec, heading, body, pins = resolve_export(
        db,
        matter_id,
        mode=mode,
        output_id=output_id,
        message_id=message_id,
        conversation_id=conversation_id,
        run_id=run_id,
        title=title,
    )
    filename = docx_filename(heading if rec is None else rec.filename or heading)
    data = build_docx(title=heading, body=body, pins=pins)
    rec = _ensure_output(db, actor, matter_id, rec, filename, body)
    _put_output_bytes(db, actor, config, rec, data, filename)
    audit(db, actor.id, actor.org_id, "output.docx", "output", rec.id, filename)
    db.commit()
    db.refresh(rec)
    return rec, data, filename


@router.get("/matters/{matter_id}/outputs")
def list_outputs(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    rows = db.query(Output).filter(Output.matter_id == matter_id).order_by(Output.created_at.desc()).all()
    return {
        "outputs": [
            {
                "id": o.id,
                "filename": o.filename,
                "mime": o.mime,
                "byte_size": o.byte_size,
                "object_key": o.object_key or "",
                "text_body": o.text_body,
            }
            for o in rows
        ]
    }


@router.post("/matters/{matter_id}/outputs")
def create_output(
    matter_id: str,
    body: OutputIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot write output")
    rec = Output(
        matter_id=matter.id,
        filename=body.filename or "note.md",
        mime=body.mime or "text/markdown",
        text_body=body.content or "",
        byte_size=len((body.content or "").encode("utf-8")),
        created_by=actor.id,
        object_key="",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"output": {"id": rec.id, "filename": rec.filename, "mime": rec.mime, "byte_size": rec.byte_size}}


@router.get("/outputs/{output_id}")
def get_output(output_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    rec = db.get(Output, output_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="output not found")
    _get_matter(db, actor, rec.matter_id)
    return {
        "output": {
            "id": rec.id,
            "filename": rec.filename,
            "mime": rec.mime,
            "byte_size": rec.byte_size,
            "object_key": rec.object_key or "",
            "content": rec.text_body,
        }
    }


@router.get("/outputs/{output_id}/docx")
@router.post("/outputs/{output_id}/docx")
def output_docx(
    output_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> Response:
    rec = db.get(Output, output_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="output not found")
    _get_matter(db, actor, rec.matter_id)
    rec, data, filename = build_and_store(
        db, actor, config, rec.matter_id, mode="output", output_id=rec.id
    )
    return _file_response(data, filename, DOCX_MIME)


def _rebuild_office_bytes(rec: Output) -> tuple[bytes, str, str] | None:
    """Rebuild DOCX/XLSX/PPTX from text_body when object store is empty (local/tests)."""
    kind = normalize_kind("", filename=rec.filename or "", mime=rec.mime or "")
    if not kind:
        return None
    data, mime, name = produce_office(
        kind=kind,
        title=(rec.filename or "Donna deliverable").rsplit(".", 1)[0],
        body=rec.text_body or "",
        filename=rec.filename or "",
    )
    return data, mime, name


@router.get("/outputs/{output_id}/download")
def output_download(
    output_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> Response:
    rec = db.get(Output, output_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="output not found")
    _get_matter(db, actor, rec.matter_id)
    if rec.object_key:
        name = rec.filename or "deliverable.docx"
        mime = rec.mime or DOCX_MIME
        if rec.object_key.startswith("local:"):
            from pathlib import Path as _Path

            path = _Path(rec.object_key[len("local:"):])
            if not path.is_file():
                raise HTTPException(status_code=404, detail="local output file missing")
            return _file_response(path.read_bytes(), name, mime)
        target = _store_target(db, actor.org_id, config)
        try:
            data = get_bytes(target, config, rec.object_key)
        except EgressDenied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ObjectStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return _file_response(data, name, mime)
    rebuilt = _rebuild_office_bytes(rec)
    if rebuilt is not None:
        data, mime, name = rebuilt
        return _file_response(data, name, mime)
    raise HTTPException(status_code=404, detail="output has no stored object; POST /v1/outputs/{id}/docx first")


@router.get("/matters/{matter_id}/exports/docx")
@router.post("/matters/{matter_id}/exports/docx")
def matter_export_docx(
    matter_id: str,
    body: ExportIn | None = None,
    mode: str = Query("output"),
    output_id: str | None = Query(None),
    message_id: str | None = Query(None),
    conversation_id: str | None = Query(None),
    run_id: str | None = Query(None),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> Response:
    matter = _get_matter(db, actor, matter_id)
    payload = body
    rec, data, filename = build_and_store(
        db,
        actor,
        config,
        matter.id,
        mode=(payload.mode if payload and payload.mode else mode) or "output",
        output_id=(payload.output_id if payload else None) or output_id,
        message_id=(payload.message_id if payload else None) or message_id,
        conversation_id=(payload.conversation_id if payload else None) or conversation_id,
        run_id=(payload.run_id if payload else None) or run_id,
        title=(payload.title if payload else "") or "",
    )
    return _file_response(data, filename, DOCX_MIME)
