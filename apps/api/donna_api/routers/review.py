from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor
from donna_api.models import ReviewRow, ReviewTable
from donna_api.docx_export import CSV_MIME
from donna_api.review_tables import ReviewSchemaError, export_table_csv, parse_schema, run_review_stub, table_out
from donna_api.routers.matters import _can_edit, _get_matter

router = APIRouter(tags=["review"])


class ReviewIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str = "Review"
    columns: list[dict] = Field(default_factory=list, alias="schema")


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
def run_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="reviewers and above can run tables")
    try:
        rows = run_review_stub(db, t)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    return {"table": table_out(t), "rows": rows, "mode": "stub"}


@router.get("/review-tables/{table_id}/export")
def export_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> Response:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review table not found")
    _get_matter(db, actor, t.matter_id)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    try:
        data = export_table_csv(t, rows)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    name = "".join(c if c.isalnum() or c in "._- " else "_" for c in (t.name or "review")).strip() or "review"
    return Response(
        content=data,
        media_type=CSV_MIME,
        headers={
            "Content-Disposition": f'attachment; filename="{name}.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )

