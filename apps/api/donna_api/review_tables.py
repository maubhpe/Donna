"""Tabular review. Columns = questions, rows = documents. No stub cells."""

from __future__ import annotations

import io
import json
from typing import Any

from sqlalchemy.orm import Session

from donna_api.docx_export import build_review_csv
from donna_api.extract import NOT_FOUND, extract_field, pin_from_extract
from donna_api.models import Chunk, File, ReviewRow, ReviewTable


class ReviewSchemaError(ValueError):
    pass


def parse_schema(raw: Any) -> list[dict[str, str]]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except json.JSONDecodeError as exc:
            raise ReviewSchemaError("schema must be JSON") from exc
    if not isinstance(raw, list):
        raise ReviewSchemaError("schema must be a list of columns")
    cols: list[dict[str, str]] = []
    for i, col in enumerate(raw):
        if not isinstance(col, dict):
            continue
        key = str(col.get("key") or col.get("name") or f"col_{i + 1}").strip()
        if not key:
            continue
        entry = {
            "key": key,
            "label": str(col.get("label") or col.get("name") or key),
            "type": str(col.get("type") or "text"),
            "prompt": str(col.get("prompt") or col.get("question") or ""),
        }
        skill_id = str(col.get("skill_id") or "").strip()
        skill_slug = str(col.get("skill_slug") or "").strip()
        if skill_id:
            entry["skill_id"] = skill_id
        if skill_slug:
            entry["skill_slug"] = skill_slug
        cols.append(entry)
    if not cols:
        raise ReviewSchemaError("schema needs at least one column")
    return cols


def table_out(table: ReviewTable, rows: list[ReviewRow] | None = None) -> dict:
    schema = []
    try:
        schema = parse_schema(table.schema_json)
    except ReviewSchemaError:
        schema = []
    payload: dict[str, Any] = {
        "id": table.id,
        "matter_id": table.matter_id,
        "name": table.name,
        "schema": schema,
        "columns": schema,
        "mode": "extract",
    }
    if rows is not None:
        payload["rows"] = [
            {
                "id": r.id,
                "field_key": r.field_key,
                "field_value": r.field_value,
                "locator": r.locator,
                "file_id": r.file_id,
                "row_index": r.row_index,
                "pin": {
                    "file_id": r.file_id,
                    "locator": r.locator or "",
                    "chunk_id": None,
                    "ordinal": 0,
                    "start": None,
                    "end": None,
                    "snippet": r.field_value or "",
                    "quote": r.field_value or "",
                    "href": f"/v1/files/{r.file_id}/span" if r.file_id else "",
                },
            }
            for r in rows
        ]
    return payload


def _file_text(db: Session, file_id: str) -> tuple[str, str, str | None, int]:
    chunks = (
        db.query(Chunk)
        .filter(Chunk.file_id == file_id)
        .order_by(Chunk.ordinal, Chunk.locator)
        .all()
    )
    if not chunks:
        return "", "", None, 0
    text = "\n\n".join(c.text or "" for c in chunks)
    first = chunks[0]
    return text, first.locator or "", first.id, first.ordinal or 0


def _column_question(db: Session, col: dict[str, str]) -> str:
    """Ad-hoc prompt wins; otherwise skill description/body; else label/key."""
    prompt = (col.get("prompt") or "").strip()
    if prompt:
        return prompt
    skill_ref = (col.get("skill_id") or col.get("skill_slug") or "").strip()
    if skill_ref:
        from donna_api.models import Skill

        skill = db.get(Skill, skill_ref) or db.query(Skill).filter(Skill.slug == skill_ref).first()
        if skill is not None:
            for candidate in (skill.description, skill.body, skill.name):
                if (candidate or "").strip():
                    return candidate.strip()
    return (col.get("label") or col.get("key") or "extract").strip()


def run_review_table(
    db: Session,
    table: ReviewTable,
    config: dict | None = None,
    file_ids: list[str] | None = None,
) -> list[dict]:
    """Fill cells from that-file-only extract + verify_span. Never calls a model host.

    file_ids=None → all matter files (legacy). file_ids=[] → no rows.
    file_ids=[...] → only those matter files (order preserved).
    """
    del config
    schema = parse_schema(table.schema_json)
    q = db.query(File).filter(File.matter_id == table.matter_id, File.deleted_at.is_(None))
    if file_ids is None:
        files = q.order_by(File.filename).all()
    else:
        wanted = [fid for fid in file_ids if isinstance(fid, str) and fid.strip()]
        if not wanted:
            files = []
        else:
            by_id = {f.id: f for f in q.filter(File.id.in_(wanted)).all()}
            files = [by_id[fid] for fid in wanted if fid in by_id]
    db.query(ReviewRow).filter(ReviewRow.table_id == table.id).delete()
    out: list[dict] = []
    for idx, rec in enumerate(files):
        text, loc, chunk_id, ordinal = _file_text(db, rec.id)
        for col in schema:
            question = _column_question(db, col)
            hit = extract_field(text, question)
            value = hit["answer"] if hit.get("verified") else NOT_FOUND
            if "(stub)" in (value or "").lower():
                value = NOT_FOUND
            row = ReviewRow(
                table_id=table.id,
                file_id=rec.id,
                row_index=idx,
                field_key=col["key"],
                field_value=value,
                locator=rec.filename or loc,
            )
            db.add(row)
            db.flush()
            pin = pin_from_extract(
                file_id=rec.id,
                locator=row.locator or loc,
                extracted=hit,
                filename=rec.filename,
                chunk_id=chunk_id,
                ordinal=ordinal,
            )
            out.append(
                {
                    "id": row.id,
                    "field_key": row.field_key,
                    "field_value": row.field_value,
                    "locator": row.locator,
                    "file_id": rec.id,
                    "row_index": idx,
                    "pin": pin,
                }
            )
    return out


def rows_as_dicts(rows: list[ReviewRow]) -> list[dict]:
    return [
        {
            "row_index": r.row_index,
            "field_key": r.field_key,
            "field_value": r.field_value,
            "locator": r.locator or "",
            "file_id": r.file_id or "",
        }
        for r in rows
    ]


def export_table_csv(table: ReviewTable, rows: list[ReviewRow]) -> bytes:
    schema = parse_schema(table.schema_json)
    return build_review_csv(schema, rows_as_dicts(rows))


XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def export_table_xlsx(table: ReviewTable, rows: list[ReviewRow]) -> bytes:
    from openpyxl import Workbook

    schema = parse_schema(table.schema_json)
    keys = [c["key"] for c in schema]
    labels = [c["label"] for c in schema]
    grouped: dict[int, dict] = {}
    for r in rows:
        bucket = grouped.setdefault(
            int(r.row_index or 0),
            {"locator": r.locator or "", "file_id": r.file_id or "", "fields": {}},
        )
        if r.locator:
            bucket["locator"] = r.locator
        if r.file_id:
            bucket["file_id"] = r.file_id
        bucket["fields"][r.field_key] = r.field_value or ""
    wb = Workbook()
    ws = wb.active
    ws.title = (table.name or "Review")[:31] or "Review"
    ws.append(["Source", "file_id", *labels])
    for idx in sorted(grouped):
        bucket = grouped[idx]
        ws.append(
            [bucket["locator"], bucket["file_id"], *[bucket["fields"].get(k, NOT_FOUND) for k in keys]]
        )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
