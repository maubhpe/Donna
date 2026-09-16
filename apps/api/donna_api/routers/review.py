from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import ReviewRow, ReviewTable
from donna_api.review_tables import (
    ReviewSchemaError,
    XLSX_MIME,
    export_table_xlsx,
    parse_schema,
    run_review_table,
    table_out,
)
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
    """

    primary_file_id: str | None = None
    correlate_file_ids: list[str] = Field(default_factory=list)
    correlate_mode: str = "correlate"
    file_ids: list[str] | None = None
    all_files: bool = False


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
    mode = (payload.correlate_mode or "correlate").strip().lower()
    if mode not in {"correlate", "intersect"}:
        mode = "correlate"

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
