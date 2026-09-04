from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import ReviewRow, ReviewTable
from donna_api.docx_export import CSV_MIME, XLSX_MIME
from donna_api.review_tables import (
    ReviewSchemaError,
    export_table_csv,
    export_table_xlsx,
    override_cell,
    parse_schema,
    run_review,
    table_out,
)
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["review"])


class ReviewIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str = "Review"
    columns: list[dict] = Field(default_factory=list, alias="schema")


class CellOverrideIn(BaseModel):
    value: str = ""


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
    import json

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


@router.post("/review-tables/{table_id}/run")
def run_table(
    table_id: str,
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
    try:
        rows = run_review(db, t, config=config)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    return {"table": table_out(t), "rows": rows, "mode": "extract"}


@router.patch("/review-tables/{table_id}/rows/{row_id}")
def patch_cell(
    table_id: str,
    row_id: str,
    body: CellOverrideIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    """Lawyer override of a single cell. Audited; clears model pin."""
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot edit review cells")
    row = db.get(ReviewRow, row_id)
    if row is None or row.table_id != t.id:
        raise HTTPException(status_code=404, detail="cell not found")
    override_cell(db, row, value=body.value, actor_id=actor.id)
    audit(
        db,
        actor.id,
        actor.org_id,
        "review.override",
        "review_row",
        row.id,
        detail=f"field={row.field_key}",
    )
    db.commit()
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    return {"table": table_out(t, rows)}


@router.get("/review-tables/{table_id}/export")
def export_table(
    table_id: str,
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> Response:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    _get_matter(db, actor, t.matter_id)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    name = "".join(c if c.isalnum() or c in "._- " else "_" for c in (t.name or "review")).strip() or "review"
    try:
        if format == "xlsx":
            data = export_table_xlsx(t, rows)
            media = XLSX_MIME
            filename = f"{name}.xlsx"
        else:
            data = export_table_csv(t, rows)
            media = CSV_MIME
            filename = f"{name}.csv"
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
