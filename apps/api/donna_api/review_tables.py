"""Tabular review with a column schema. Reimplemented (not AGPL paste)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from donna_api.docx_export import build_review_csv
from donna_api.models import File, ReviewRow, ReviewTable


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
        cols.append(
            {
                "key": key,
                "label": str(col.get("label") or key),
                "type": str(col.get("type") or "text"),
                "prompt": str(col.get("prompt") or ""),
            }
        )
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
                },
            }
            for r in rows
        ]
    return payload


def run_review_stub(db: Session, table: ReviewTable) -> list[dict]:
    """Fill cells from the column schema without calling a public model host.

    Each vault file becomes a row. With no files, one stub row is still emitted
    so the schema can be exercised in tests and empty matters.
    """
    schema = parse_schema(table.schema_json)
    files = db.query(File).filter(File.matter_id == table.matter_id, File.deleted_at.is_(None)).all()
    db.query(ReviewRow).filter(ReviewRow.table_id == table.id).delete()
    sources: list[File | None] = list(files) if files else [None]
    out: list[dict] = []
    for idx, rec in enumerate(sources):
        for col in schema:
            locator = rec.filename if rec is not None else ""
            fid = rec.id if rec is not None else None
            if rec is not None:
                value = f"(stub) {col['label']} · {rec.filename}"
            else:
                value = f"(stub) {col['label']}"
            row = ReviewRow(
                table_id=table.id,
                file_id=fid,
                row_index=idx,
                field_key=col["key"],
                field_value=value,
                locator=locator,
            )
            db.add(row)
            db.flush()
            out.append(
                {
                    "id": row.id,
                    "field_key": row.field_key,
                    "field_value": row.field_value,
                    "locator": row.locator,
                    "file_id": fid,
                    "row_index": idx,
                    "pin": {
                        "file_id": fid,
                        "locator": locator,
                        "chunk_id": None,
                        "ordinal": 0,
                        "start": None,
                        "end": None,
                        "snippet": value,
                    },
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

