from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.deletes import purge_review_table
from donna_api.models import ReviewRow, ReviewTable
from donna_api.review_tables import (
    DEFAULT_COLUMNS,
    ReviewSchemaError,
    XLSX_MIME,
    export_table_xlsx,
    parse_schema,
    persist_xlsx_to_matter_outputs,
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
    """Matter-primary: selected Matter Files → one source row each.

    Libraries are chosen per column (schema ``library_mode`` / ``library_keys``), not per run.
    Legacy primary_file_id / file_ids / all_files still accepted as Matter File selection;
    correlate enrich/intersect is no longer applied.
    """

    matter_file_ids: list[str] = Field(default_factory=list)
    # Legacy bridges
    # Pre-0.5.3 per-Matter-File compare map: accepted so old clients do not 422, then ignored.
    library_compare_by_file: dict[str, str] = Field(default_factory=dict)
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
        schema = parse_schema(body.columns or DEFAULT_COLUMNS)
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


@router.delete("/review-tables/{table_id}")
def delete_table(
    table_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Delete one Review Table and its rows/cells. Matter Files and Outputs stay."""
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot delete review tables")
    removed = purge_review_table(db, t)
    audit(db, actor.id, actor.org_id, "review.delete", "review_table", table_id)
    db.commit()
    return {"ok": True, "deleted_rows": removed}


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

    matter_ids = [
        fid.strip()
        for fid in (payload.matter_file_ids or [])
        if isinstance(fid, str) and fid.strip()
    ]
    primary = (payload.primary_file_id or "").strip() or None
    legacy_file_ids: list[str] | None
    if matter_ids:
        legacy_file_ids = None
    elif primary:
        legacy_file_ids = None
    elif payload.all_files or payload.file_ids is None:
        legacy_file_ids = None
    else:
        legacy_file_ids = list(payload.file_ids)
        if not legacy_file_ids:
            raise HTTPException(
                status_code=400,
                detail="select at least one Matter File",
            )

    try:
        rows = run_review_table(
            db,
            t,
            config=config,
            file_ids=legacy_file_ids,
            matter_file_ids=matter_ids or None,
            primary_file_id=primary if not matter_ids else None,
        )
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if (matter_ids or primary) and not rows:
        raise HTTPException(status_code=400, detail="Matter File not found in this matter")

    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    source_files = sorted(
        {r.get("file_id") for r in rows if isinstance(r, dict) and r.get("row_kind") == "source" and r.get("file_id")}
    )
    library_cells = sum(1 for r in rows if isinstance(r, dict) and r.get("verdict"))
    return {
        "table": table_out(t),
        "rows": rows,
        "mode": "extract",
        "matter_file_ids": matter_ids or source_files,
        "source_row_count": len({r.get("row_index") for r in rows if isinstance(r, dict) and r.get("row_kind") == "source"}),
        "library_cell_count": library_cells,
        # Legacy echo (per-file compare and correlate enrich are retired)
        "library_compare_by_file": {},
        "compare_row_count": 0,
        "primary_file_id": primary or (source_files[0] if len(source_files) == 1 else None),
        "correlate_file_ids": [],
        "correlate_mode": "correlate",
        "compare_cells": 0,
    }


@router.get("/review-tables/{table_id}/export")
def export_table(
    table_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> Response:
    """Export anytime → download + persist workbook to Matter Outputs (no cite gate)."""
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
    filename = f"{name}.xlsx"
    try:
        out = persist_xlsx_to_matter_outputs(
            db,
            matter_id=t.matter_id,
            filename=filename,
            data=data,
            actor_id=actor.id,
            config=config,
        )
        audit(db, actor.id, actor.org_id, "review.export", "output", out.id)
        db.commit()
        output_id = out.id
    except Exception:
        db.rollback()
        output_id = ""
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-Type-Options": "nosniff",
    }
    if output_id:
        headers["X-Donna-Output-Id"] = output_id
    return Response(
        content=data,
        media_type=XLSX_MIME,
        headers=headers,
    )
