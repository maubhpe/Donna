from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from donna_api.audit import audit
from donna_api.db import get_db
from donna_api.deps import Actor, get_actor, settings_dep
from donna_api.models import File, Output, ReviewCell, ReviewRow, ReviewTable
from donna_api.orchestrate import run_specialist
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


def _cols(table: ReviewTable) -> list[dict]:
    try:
        data = json.loads(table.schema_json or "[]")
    except json.JSONDecodeError:
        data = []
    if not isinstance(data, list):
        return []
    out = []
    for i, col in enumerate(data):
        if not isinstance(col, dict):
            continue
        key = str(col.get("key") or f"col_{i+1}")
        out.append({"key": key, "name": str(col.get("name") or key), "prompt": str(col.get("prompt") or "")})
    return out


def _table_out(db: Session, table: ReviewTable) -> dict:
    cols = _cols(table)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    cells = db.query(ReviewCell).filter(ReviewCell.table_id == table.id).all()
    cell_map = {(c.row_id, c.column_key): c for c in cells}
    row_out = []
    for r in rows:
        row_cells = []
        for col in cols:
            c = cell_map.get((r.id, col["key"]))
            cites = []
            if c:
                try:
                    cites = json.loads(c.citations_json or "[]")
                except json.JSONDecodeError:
                    cites = []
            row_cells.append(
                {
                    "id": c.id if c else "",
                    "column_key": col["key"],
                    "value": c.value if c else "",
                    "status": c.status if c else "empty",
                    "citations": cites,
                }
            )
        row_out.append(
            {
                "id": r.id,
                "label": r.label or r.field_key,
                "file_id": r.file_id,
                "locator": r.locator,
                "cells": row_cells,
            }
        )
    return {
        "id": table.id,
        "matter_id": table.matter_id,
        "name": table.name,
        "columns": cols,
        "rows": row_out,
    }


def _ensure_cells(db: Session, table: ReviewTable) -> None:
    cols = _cols(table)
    rows = db.query(ReviewRow).filter(ReviewRow.table_id == table.id).all()
    existing = {(c.row_id, c.column_key) for c in db.query(ReviewCell).filter(ReviewCell.table_id == table.id)}
    for r in rows:
        for col in cols:
            key = (r.id, col["key"])
            if key in existing:
                continue
            db.add(
                ReviewCell(
                    table_id=table.id,
                    row_id=r.id,
                    column_key=col["key"],
                    value="",
                    status="empty",
                )
            )


@router.get("/matters/{matter_id}/reviews")
def list_reviews(matter_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    _get_matter(db, actor, matter_id)
    tables = db.query(ReviewTable).filter(ReviewTable.matter_id == matter_id).all()
    return {"reviews": [_table_out(db, t) for t in tables]}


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
    cols = []
    for i, c in enumerate(body.columns or []):
        key = (c.key or c.name or f"col_{i+1}").strip().lower().replace(" ", "_")
        cols.append({"key": key, "name": c.name, "prompt": c.prompt})
    if not cols:
        cols = [
            {"key": "extract", "name": "Extract", "prompt": "Extract the key facts from this document."},
            {"key": "risk", "name": "Risk", "prompt": "Note legal or commercial risks."},
        ]
    t = ReviewTable(matter_id=matter.id, name=body.name or "Review", schema_json=json.dumps(cols))
    db.add(t)
    audit(db, actor.id, actor.org_id, "review.create", "review_table")
    db.commit()
    db.refresh(t)
    return {"review": _table_out(db, t)}


@router.get("/reviews/{table_id}")
def get_review(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    _get_matter(db, actor, t.matter_id)
    return {"review": _table_out(db, t)}


@router.post("/reviews/{table_id}/rows/from-vault")
def rows_from_vault(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot edit review")
    files = db.query(File).filter(File.matter_id == matter.id, File.deleted_at.is_(None)).all()
    have = {r.file_id for r in db.query(ReviewRow).filter(ReviewRow.table_id == t.id)}
    added = 0
    for f in files:
        if f.id in have:
            continue
        db.add(ReviewRow(table_id=t.id, file_id=f.id, label=f.filename, field_key=f.filename, locator="doc"))
        added += 1
    _ensure_cells(db, t)
    db.commit()
    return {"review": _table_out(db, t), "added": added}


def _run_cell(db: Session, config: dict, actor: Actor, table: ReviewTable, cell: ReviewCell) -> ReviewCell:
    row = db.get(ReviewRow, cell.row_id)
    cols = {c["key"]: c for c in _cols(table)}
    col = cols.get(cell.column_key) or {"prompt": cell.column_key, "name": cell.column_key}
    prompt = col.get("prompt") or col.get("name") or cell.column_key
    query = f"{prompt}\nDocument: {row.label if row else ''}"
    box = Sandbox(db, config, table.matter_id, actor.id)
    search = box.invoke("vault_search", query=query, k=4)
    hits = (search.data or {}).get("hits") or []
    if row and row.file_id:
        read = box.invoke("read_file", file_id=row.file_id)
        excerpt = (read.data or {}).get("text") or ""
    else:
        excerpt = ""
    note = run_specialist(
        db,
        config,
        matter_id=table.matter_id,
        org_id=actor.org_id,
        actor_id=actor.id,
        worker_type="reviewer",
        query=query,
    )
    value = note.get("text") or ""
    if not value:
        quotes = " ".join(h.get("quote") or "" for h in hits[:2])
        value = (quotes or excerpt[:800] or "No vault passage matched this column.").strip()
    cell.value = value[:4000]
    cell.status = "done" if note.get("status") == "completed" else "done"
    cell.citations_json = json.dumps(hits[:6])
    cell.model_name = note.get("model_name") or ""
    return cell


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
    matter = _get_matter(db, actor, t.matter_id)
    if not actor.has("reviewer"):
        raise HTTPException(status_code=403, detail="cannot run review")
    _ensure_cells(db, t)
    db.flush()
    cells = db.query(ReviewCell).filter(ReviewCell.table_id == t.id).all()
    for cell in cells:
        _run_cell(db, config, actor, t, cell)
    audit(db, actor.id, actor.org_id, "review.run", "review_table", t.id)
    db.commit()
    return {"review": _table_out(db, t)}


@router.post("/reviews/{table_id}/cells/{cell_id}/run")
def run_cell(
    table_id: str,
    cell_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
    config: dict = Depends(settings_dep),
) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    _get_matter(db, actor, t.matter_id)
    cell = db.get(ReviewCell, cell_id)
    if cell is None or cell.table_id != t.id:
        raise HTTPException(status_code=404, detail="cell not found")
    _run_cell(db, config, actor, t, cell)
    db.commit()
    return {"review": _table_out(db, t)}


@router.delete("/reviews/{table_id}")
def delete_review(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    t = db.get(ReviewTable, table_id)
    if t is None:
        raise HTTPException(status_code=404, detail="review not found")
    matter = _get_matter(db, actor, t.matter_id)
    if not _can_edit(db, actor, matter):
        raise HTTPException(status_code=403, detail="cannot delete")
    db.query(ReviewCell).filter(ReviewCell.table_id == t.id).delete()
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
def create_review_table(matter_id: str, body: TableIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    data = create_review(matter_id, body, db, actor)
    return {"table": data["review"]}


@router.get("/review-tables/{table_id}")
def get_review_table(table_id: str, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
    data = get_review(table_id, db, actor)
    return {"table": data["review"]}


class RowsIn(BaseModel):
    file_ids: list[str] = Field(default_factory=list)


@router.post("/review-tables/{table_id}/rows")
def review_table_rows(table_id: str, body: RowsIn | None = None, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)) -> dict:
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
    return {"table": data["review"]}
