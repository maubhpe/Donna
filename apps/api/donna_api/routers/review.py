from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import Output, ReviewRow, ReviewTable
from donna_api.review_tables import (
    ReviewSchemaError,
    XLSX_MIME,
    export_table_csv,
    export_table_xlsx,
    parse_schema,
    run_review_table,
    run_tabular_fill,
    table_out,
)
from donna_api.docx_export import CSV_MIME
from donna_api.routers.outputs import _put_output_bytes
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["review"])


class ReviewIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str = "Review"
    columns: list[dict] = Field(default_factory=list, alias="schema")


class ReviewPatch(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str | None = None
    columns: list[dict] | None = Field(default=None, alias="schema")


class RunIn(BaseModel):
    """F2: primary_file_id (+ optional correlate) is the preferred run shape.

    correlate_mode: correlate (enrich from extra files) | intersect (require overlap).
    Legacy: all_files / file_ids still accepted and collapse to primary=first,
    correlate=rest (one analysis row — not one row per file).

    CH3b tabular: row_file_ids = document rows (one grid row per matter file).
    outstanding_only skips cells that already have a stored answer; lease_id
    prevents concurrent Fill runs from clobbering each other.
    """

    primary_file_id: str | None = None
    correlate_file_ids: list[str] = Field(default_factory=list)
    correlate_mode: str = "correlate"
    file_ids: list[str] | None = None
    all_files: bool = False
    # CH3b — Tabular Review (document rows)
    row_file_ids: list[str] = Field(default_factory=list)
    column_keys: list[str] = Field(default_factory=list)
    outstanding_only: bool = True
    lease_id: str | None = None


@router.get("/matters/{matter_id}/review-tables")
def list_tables(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    rows = db.query(ReviewTable).filter(ReviewTable.matter_id == matter_id).all()
    return {"tables": [table_out(t) for t in rows]}


@router.post("/matters/{matter_id}/review-tables")
def create_table(
    matter_id: str,
    body: ReviewIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot create review tables")
    try:
        schema = parse_schema(body.columns)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    t = ReviewTable(matter_id=matter.id, name=body.name, schema_json=json.dumps(schema))
    db.add(t)
    audit(db, actor.id, actor.org_id, "review.create", "review_table")
    db.commit()
    db.refresh(t)
    return {"table": table_out(t)}


@router.get("/review-tables/{table_id}")
def get_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    _get_matter(db, actor, t.matter_id)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    return {"table": table_out(t, rows)}


@router.patch("/review-tables/{table_id}")
def patch_table(
    table_id: str,
    body: ReviewPatch,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot edit review tables")
    if body.name is not None:
        name = body.name.strip() or "Review"
        t.name = name
    if body.columns is not None:
        try:
            schema = parse_schema(body.columns)
        except ReviewSchemaError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        t.schema_json = json.dumps(schema)
    audit(db, actor.id, actor.org_id, "review.patch", "review_table", t.id)
    db.commit()
    db.refresh(t)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    return {"table": table_out(t, rows)}


@router.post("/review-tables/{table_id}/run")
def run_table(
    table_id: str,
    body: RunIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    _get_matter(db, actor, t.matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="reviewers and above can run tables")
    payload = body or RunIn()
    primary = (payload.primary_file_id or "").strip() or None
    correlate = [
        fid.strip()
        for fid in (payload.correlate_file_ids or [])
        if isinstance(fid, str) and fid.strip()
    ]
    row_ids = [
        fid.strip()
        for fid in (payload.row_file_ids or [])
        if isinstance(fid, str) and fid.strip()
    ]
    col_keys = [
        k.strip()
        for k in (payload.column_keys or [])
        if isinstance(k, str) and k.strip()
    ]
    mode = (payload.correlate_mode or "correlate").strip().lower()
    if mode not in {"correlate", "intersect"}:
        mode = "correlate"

    # CH3b tabular reshape: document rows via row_file_ids
    if row_ids:
        try:
            rows = run_tabular_fill(
                db,
                t,
                row_file_ids=row_ids,
                correlate_file_ids=correlate,
                correlate_mode=mode,
                column_keys=col_keys or None,
                outstanding_only=bool(payload.outstanding_only),
                lease_id=payload.lease_id,
                config=config,
            )
        except ReviewSchemaError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not rows:
            raise HTTPException(status_code=400, detail="no matter documents found for tabular fill")
        audit(db, actor.id, actor.org_id, "review.tabular_fill", "review_table", t.id)
        db.commit()
        stored = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
        return {
            "table": table_out(t, stored),
            "rows": rows,
            "mode": "tabular",
            "row_file_ids": row_ids,
            "correlate_file_ids": correlate,
            "correlate_mode": mode,
            "lease_id": payload.lease_id,
            "outstanding_only": bool(payload.outstanding_only),
        }

    file_ids: list[str] | None
    if primary:
        file_ids = None
    elif payload.all_files or payload.file_ids is None:
        # Legacy all-files → runner picks first as primary + rest as correlate.
        file_ids = None
    else:
        file_ids = list(payload.file_ids)
        if not file_ids:
            raise HTTPException(
                status_code=400,
                detail="select a primary file (or at least one file)",
            )
    try:
        rows = run_review_table(
            db,
            t,
            config=config,
            file_ids=file_ids,
            primary_file_id=primary,
            correlate_file_ids=correlate if primary else None,
            correlate_mode=mode,
        )
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if primary and not rows:
        raise HTTPException(status_code=400, detail="primary file not found in this matter")
    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    return {
        "table": table_out(t),
        "rows": rows,
        "mode": "extract",
        "primary_file_id": primary or (rows[0].get("file_id") if rows else None),
        "correlate_file_ids": correlate if primary else [],
        "correlate_mode": mode,
    }


@router.get("/review-tables/{table_id}/export")
def export_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> Response:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    _get_matter(db, actor, t.matter_id)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    try:
        data = export_table_xlsx(t, rows)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    name = "".join(c if c.isalnum() or c in "._- " else "_" for c in (t.name or "review")).strip() or "review"
    return Response(
        content=data,
        media_type=XLSX_MIME,
        headers={
            "Content-Disposition": f'attachment; filename="{name}.xlsx"',
            "X-Content-Type-Options": "nosniff",
        },
    )

class ExportOutputIn(BaseModel):
    """Persist CSV/XLSX to Matter Outputs only (Library never written)."""

    format: str = "xlsx"  # xlsx | csv


@router.post("/review-tables/{table_id}/export-output")
def export_table_to_matter_outputs(
    table_id: str,
    body: ExportOutputIn | None = None,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot write Matter Outputs")
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    fmt = ((body.format if body else None) or "xlsx").strip().lower()
    safe = "".join(c if c.isalnum() or c in "._- " else "_" for c in (t.name or "review")).strip() or "review"
    try:
        if fmt == "csv":
            data = export_table_csv(t, rows)
            filename = f"{safe}.csv"
            mime = CSV_MIME
        else:
            data = export_table_xlsx(t, rows)
            filename = f"{safe}.xlsx"
            mime = XLSX_MIME
            fmt = "xlsx"
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rec = Output(
        matter_id=matter.id,
        filename=filename,
        mime=mime,
        text_body="",
        byte_size=len(data),
        created_by=actor.id,
        object_key="",
    )
    db.add(rec)
    db.flush()
    _put_output_bytes(db, actor, config, rec, data, filename, mime=mime)
    audit(db, actor.id, actor.org_id, "review.export_output", "output", rec.id, filename)
    db.commit()
    db.refresh(rec)
    return {
        "output": {
            "id": rec.id,
            "filename": rec.filename,
            "mime": rec.mime,
            "byte_size": rec.byte_size,
            "object_key": rec.object_key or "",
            "matter_id": rec.matter_id,
        },
        "format": fmt,
    }
