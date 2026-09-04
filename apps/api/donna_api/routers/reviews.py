"""Compatibility review routes — same semantics as routers.review (live runner).

Unmounted by main._mount_v1 (which loads `review`). Kept in sync so two
semantics cannot diverge: run/export use review_tables.run_review.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.docx_export import CSV_MIME, XLSX_MIME
from donna_api.models import File, Output, ReviewRow, ReviewTable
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
from donna_api.sandbox import Sandbox

router = APIRouter(tags=["reviews"])


class ColumnIn(BaseModel):
    key: str = ""
    name: str
    prompt: str = ""


class TableIn(BaseModel):
    name: str = "Review"
    columns: list[ColumnIn] = Field(default_factory=list)


class OutputIn(BaseModel):
    filename: str = "note.md"
    content: str = ""
    mime: str = "text/markdown"


class CellOverrideIn(BaseModel):
    value: str = ""


def _schema_from_body(columns: list[ColumnIn]) -> list[dict]:
    cols = []
    for i, c in enumerate(columns or []):
        key = (c.key or c.name or f"col_{i + 1}").strip().lower().replace(" ", "_")
        cols.append(
            {
                "key": key,
                "label": c.name,
                "name": c.name,
                "type": "text",
                "prompt": c.prompt,
            }
        )
    if not cols:
        cols = [
            {
                "key": "extract",
                "label": "Extract",
                "name": "Extract",
                "type": "text",
                "prompt": "Extract the key facts from this document.",
            },
            {
                "key": "risk",
                "label": "Risk",
                "name": "Risk",
                "type": "text",
                "prompt": "Note legal or commercial risks.",
            },
        ]
    return parse_schema(cols)


@router.get("/matters/{matter_id}/reviews")
def list_reviews(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    tables = db.query(ReviewTable).filter(ReviewTable.matter_id == matter_id).all()
    return {"reviews": [table_out(t) for t in tables]}


@router.post("/matters/{matter_id}/reviews")
def create_review(
    matter_id: str,
    body: TableIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot create review")
    try:
        cols = _schema_from_body(body.columns)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    t = ReviewTable(matter_id=matter.id, name=body.name or "Review", schema_json=json.dumps(cols))
    db.add(t)
    audit(db, actor.id, actor.org_id, "review.create", "review_table")
    db.commit()
    db.refresh(t)
    return {"review": table_out(t)}


@router.get("/reviews/{table_id}")
def get_review(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    _get_matter(db, actor, t.matter_id)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == t.id).order_by(ReviewRow.row_index).all()
    return {"review": table_out(t, rows)}


@router.post("/reviews/{table_id}/rows/from-vault")
def rows_from_vault(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot edit review")
    files = db.query(File).filter(File.matter_id == matter.id, File.deleted_at.is_(None)).all()
    return {"review": table_out(t), "added": len(files)}


@router.post("/reviews/{table_id}/run")
def run_table(
    table_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    _get_matter(db, actor, t.matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="cannot run review")
    try:
        rows = run_review(db, t, config=config)
    except ReviewSchemaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    return {"review": table_out(t), "rows": rows, "mode": "extract"}


@router.patch("/reviews/{table_id}/rows/{row_id}")
def patch_review_cell(
    table_id: str,
    row_id: str,
    body: CellOverrideIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot edit review")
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
    return {"review": table_out(t, rows)}


@router.delete("/reviews/{table_id}")
def delete_review(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot delete")
    db.query(ReviewRow).filter(ReviewRow.table_id == t.id).delete()
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.get("/matters/{matter_id}/outputs")
def list_outputs(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    rows = db.query(Output).filter(Output.matter_id == matter_id).all()
    return {
        "outputs": [
            {"id": o.id, "filename": o.filename, "mime": o.mime, "byte_size": o.byte_size} for o in rows
        ]
    }


@router.post("/matters/{matter_id}/outputs")
def create_output(
    matter_id: str,
    body: OutputIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    matter = _get_matter(db, actor, matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot write output")
    box = Sandbox(db, config, matter.id, actor.id)
    written = box.invoke("write_output", filename=body.filename, content=body.content, mime=body.mime)
    if not written.ok:
        raise HTTPException(status_code=400, detail=written.error or "write_output failed")
    db.commit()
    return {"output": written.data}


@router.get("/outputs/{output_id}")
def get_output(output_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    o = db.get(Output, output_id)
    if o is None:
        raise HTTPException(status_code=404, detail="output not found")
    _get_matter(db, actor, o.matter_id)
    return {
        "output": {
            "id": o.id,
            "filename": o.filename,
            "mime": o.mime,
            "byte_size": o.byte_size,
            "content": o.text_body,
        }
    }


@router.get("/matters/{matter_id}/review-tables")
def list_review_tables(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    data = list_reviews(matter_id, db, actor)
    return {"tables": data["reviews"]}


@router.post("/matters/{matter_id}/review-tables")
def create_review_table(
    matter_id: str, body: TableIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)
) -> dict:
    data = create_review(matter_id, body, db, actor)
    return {"table": data["review"]}


@router.get("/review-tables/{table_id}")
def get_review_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    data = get_review(table_id, db, actor)
    return {"table": data["review"]}


class RowsIn(BaseModel):
    file_ids: list[str] = Field(default_factory=list)


@router.post("/review-tables/{table_id}/rows")
def review_table_rows(
    table_id: str, body: RowsIn | None = None, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)
) -> dict:
    data = rows_from_vault(table_id, db, actor)
    return {"table": data["review"], "added": data.get("added", 0)}


@router.post("/review-tables/{table_id}/run")
def review_table_run(
    table_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    data = run_table(table_id, db, actor, config)
    return {"table": data["review"], "rows": data.get("rows"), "mode": data.get("mode", "extract")}


@router.get("/review-tables/{table_id}/export")
def review_table_export(
    table_id: str,
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
) -> Response:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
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
