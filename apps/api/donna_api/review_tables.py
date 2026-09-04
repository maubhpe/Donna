"""Tabular review with a column schema. Per-cell extract + verify (not AGPL paste)."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from donna_api.citations import pin_dict
from donna_api.docx_export import build_review_csv, build_review_xlsx
from donna_api.models import Chunk, File, ReviewRow, ReviewTable

NOT_FOUND = "not found"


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
                "label": str(col.get("label") or col.get("name") or key),
                "type": str(col.get("type") or "text"),
                "prompt": str(col.get("prompt") or ""),
            }
        )
    if not cols:
        raise ReviewSchemaError("schema needs at least one column")
    return cols


def _load_pin(raw: str | None) -> dict[str, Any] | None:
    if not raw or not str(raw).strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _row_pin_out(row: ReviewRow) -> dict[str, Any] | None:
    pin = _load_pin(getattr(row, "pin_json", None))
    if not pin:
        return None
    quote = str(pin.get("quote") or pin.get("snippet") or "")
    return {
        "file_id": pin.get("file_id") or row.file_id,
        "locator": pin.get("locator") or "",
        "chunk_id": pin.get("chunk_id"),
        "ordinal": int(pin.get("ordinal") or 0),
        "start": pin.get("start"),
        "end": pin.get("end"),
        "snippet": quote,
        "quote": quote,
    }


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
                "pin": _row_pin_out(r),
            }
            for r in rows
        ]
    return payload


def verify_span(source_text: str, quote: str) -> tuple[int, int] | None:
    """Return (start, end) when quote is an exact substring of the source file text.

    Never invents a locator. Empty / missing quotes fail closed.
    """
    src = source_text or ""
    q = quote or ""
    if not q or not src:
        return None
    idx = src.find(q)
    if idx < 0:
        return None
    return idx, idx + len(q)


def file_source_text(db: Session, file_id: str) -> tuple[str, list[Chunk]]:
    chunks = (
        db.query(Chunk)
        .filter(Chunk.file_id == file_id)
        .order_by(Chunk.ordinal, Chunk.locator)
        .all()
    )
    if not chunks:
        return "", []
    parts: list[str] = []
    for ch in chunks:
        parts.append(ch.text or "")
    return "\n\n".join(parts), chunks


def _prompt_tokens(column: dict[str, str]) -> list[str]:
    raw = " ".join(
        [
            str(column.get("prompt") or ""),
            str(column.get("label") or ""),
            str(column.get("key") or ""),
        ]
    )
    tokens = [t for t in re.split(r"\W+", raw.lower()) if len(t) >= 3]
    stop = {
        "the",
        "and",
        "for",
        "from",
        "this",
        "that",
        "with",
        "extract",
        "document",
        "column",
        "field",
        "value",
        "text",
        "note",
        "key",
        "facts",
    }
    return [t for t in tokens if t not in stop]


def retrieve_for_file(
    db: Session,
    *,
    matter_id: str,
    file_id: str,
    query: str,
    k: int = 8,
) -> list[dict[str, Any]]:
    """Restrict retrieval to chunks belonging to file_id only."""
    tokens = [t for t in re.split(r"\W+", (query or "").lower()) if len(t) >= 3]
    chunks = (
        db.query(Chunk)
        .filter(Chunk.matter_id == matter_id, Chunk.file_id == file_id)
        .order_by(Chunk.ordinal, Chunk.locator)
        .all()
    )
    scored: list[tuple[float, Chunk]] = []
    for ch in chunks:
        hay = (ch.tsv or "") or re.sub(r"\s+", " ", (ch.text or "").lower())
        if tokens:
            score = float(sum(1 for t in tokens if t in hay))
        else:
            score = 1.0 if (ch.text or "").strip() else 0.0
        if score > 0:
            scored.append((score, ch))
    scored.sort(key=lambda x: (-x[0], x[1].ordinal or 0))
    out: list[dict[str, Any]] = []
    for score, ch in scored[:k]:
        f = db.get(File, ch.file_id)
        snippet = (ch.text or "")[:400]
        out.append(
            {
                "chunk_id": ch.id,
                "file_id": ch.file_id,
                "filename": f.filename if f else "",
                "locator": ch.locator or "",
                "ordinal": ch.ordinal or 0,
                "quote": snippet,
                "snippet": snippet,
                "start": getattr(ch, "char_start", None),
                "end": getattr(ch, "char_end", None),
                "score": score,
                "source": "file_fts",
                "text": ch.text or "",
            }
        )
    return out


def _pick_quote_from_hit(hit: dict[str, Any], tokens: list[str]) -> str:
    text = str(hit.get("text") or hit.get("quote") or hit.get("snippet") or "").strip()
    if not text:
        return ""
    sentences = re.split(r"(?<=[.:;!?])\s+", text)
    for sent in sentences:
        low = sent.lower()
        if tokens and any(t in low for t in tokens):
            return sent.strip()[:400]
    low = text.lower()
    for t in tokens:
        idx = low.find(t)
        if idx >= 0:
            start = max(0, idx - 40)
            end = min(len(text), idx + len(t) + 120)
            snippet = text[start:end].strip()
            if snippet:
                return snippet[:400]
    return text[:400]


def _local_extract(
    hits: list[dict[str, Any]],
    column: dict[str, str],
) -> tuple[str, str, dict[str, Any] | None]:
    tokens = _prompt_tokens(column)
    if not hits:
        return NOT_FOUND, "", None
    best = hits[0]
    quote = _pick_quote_from_hit(best, tokens)
    if not quote:
        return NOT_FOUND, "", None
    value = quote.strip()
    meta = {
        "chunk_id": best.get("chunk_id"),
        "locator": best.get("locator") or "",
        "ordinal": int(best.get("ordinal") or 0),
        "filename": best.get("filename") or "",
    }
    return value, quote, meta


def _llm_extract(
    config: dict | None,
    *,
    column: dict[str, str],
    filename: str,
    hits: list[dict[str, Any]],
) -> tuple[str, str] | None:
    """Optional extract via configured local route. Returns (value, quote) or None."""
    if not config:
        return None
    try:
        from donna_shared.gateway import resolve_route
        from donna_shared.inference import InferenceNotConfigured
        from donna_api.llm import complete_chat
    except Exception:
        return None
    try:
        route = resolve_route(config, "extract", require_configured=True)
    except InferenceNotConfigured:
        return None
    except Exception:
        return None
    if not route.base_url or not route.model_id:
        return None
    context_parts = []
    for h in hits[:4]:
        loc = h.get("locator") or ""
        snippet = (h.get("text") or h.get("quote") or "")[:1200]
        context_parts.append(f"[{loc}]\n{snippet}")
    context = "\n\n".join(context_parts)[:8000]
    if not context.strip():
        return None
    prompt = column.get("prompt") or column.get("label") or column.get("key") or "Extract the field"
    messages = [
        {
            "role": "system",
            "content": (
                "You extract one field from a legal document. "
                'Reply with JSON only: {"value": "...", "quote": "..."}. '
                "quote MUST be an exact contiguous substring copied from the document. "
                'If the answer is not present, reply {"value": "not found", "quote": ""}.'
            ),
        },
        {
            "role": "user",
            "content": f"Document: {filename}\nField: {prompt}\n\nPassages:\n{context}",
        },
    ]
    try:
        raw = complete_chat(
            config=config,
            base_url=route.base_url,
            api_key=route.api_key,
            model=route.model_id,
            messages=messages,
            task_class="extract",
        )
    except Exception:
        return None
    text = (raw or "").strip()
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    value = str(data.get("value") or "").strip()
    quote = str(data.get("quote") or "").strip()
    return value, quote


def extract_field(
    db: Session,
    *,
    matter_id: str,
    file_id: str,
    column: dict[str, str],
    source_text: str,
    filename: str = "",
    config: dict | None = None,
) -> dict[str, Any]:
    """Extract one cell: file-scoped retrieve → extract → verify_span.

    On verify failure or missing evidence: value=not found, pin=null.
    """
    query = " ".join(
        [
            str(column.get("prompt") or ""),
            str(column.get("label") or ""),
            str(column.get("key") or ""),
        ]
    ).strip() or str(column.get("key") or "extract")
    hits = retrieve_for_file(
        db, matter_id=matter_id, file_id=file_id, query=query, k=8
    )

    value = NOT_FOUND
    quote = ""
    meta: dict[str, Any] | None = None

    llm = _llm_extract(config, column=column, filename=filename, hits=hits)
    if llm is not None:
        value, quote = llm
        if hits:
            meta = {
                "chunk_id": hits[0].get("chunk_id"),
                "locator": hits[0].get("locator") or "",
                "ordinal": int(hits[0].get("ordinal") or 0),
                "filename": filename or hits[0].get("filename") or "",
            }
    else:
        value, quote, meta = _local_extract(hits, column)

    if (value or "").strip().lower() == NOT_FOUND or not (quote or "").strip():
        return {"value": NOT_FOUND, "pin": None, "locator": filename or ""}

    span = verify_span(source_text, quote)
    if span is None:
        return {"value": NOT_FOUND, "pin": None, "locator": filename or ""}

    start, end = span
    locator = (meta or {}).get("locator") or ""
    pin = pin_dict(
        file_id=file_id,
        chunk_id=(meta or {}).get("chunk_id"),
        ordinal=int((meta or {}).get("ordinal") or 0),
        locator=locator,
        filename=filename or (meta or {}).get("filename") or "",
        start=start,
        end=end,
        snippet=quote,
        source="review_extract",
    )
    pin["quote"] = quote
    cell_value = value.strip() if value and value.strip() != NOT_FOUND else quote
    if cell_value != quote and cell_value not in quote and quote not in cell_value:
        cell_value = quote
    return {
        "value": cell_value[:4000],
        "pin": pin,
        "locator": filename or locator,
    }


def _cell_out(row: ReviewRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "field_key": row.field_key,
        "field_value": row.field_value,
        "locator": row.locator,
        "file_id": row.file_id,
        "row_index": row.row_index,
        "pin": _row_pin_out(row),
    }


def run_review(db: Session, table: ReviewTable, config: dict | None = None) -> list[dict]:
    """Fill review cells from vault files: extract + verify per cell.

    Empty matters yield zero rows (never fabricate documents or placeholder cells).
    """
    schema = parse_schema(table.schema_json)
    files = (
        db.query(File)
        .filter(File.matter_id == table.matter_id, File.deleted_at.is_(None))
        .order_by(File.created_at, File.filename)
        .all()
    )
    db.query(ReviewRow).filter(ReviewRow.table_id == table.id).delete()
    out: list[dict] = []
    if not files:
        return out

    for idx, rec in enumerate(files):
        source_text, _chunks = file_source_text(db, rec.id)
        for col in schema:
            result = extract_field(
                db,
                matter_id=table.matter_id,
                file_id=rec.id,
                column=col,
                source_text=source_text,
                filename=rec.filename or "",
                config=config,
            )
            pin = result.get("pin")
            row = ReviewRow(
                table_id=table.id,
                file_id=rec.id,
                row_index=idx,
                field_key=col["key"],
                field_value=str(result.get("value") or NOT_FOUND),
                locator=str(result.get("locator") or rec.filename or ""),
                pin_json=json.dumps(pin) if pin else "",
            )
            db.add(row)
            db.flush()
            out.append(_cell_out(row))
    return out


def run_review_table(db: Session, table: ReviewTable, config: dict | None = None) -> list[dict]:
    return run_review(db, table, config=config)


def override_cell(
    db: Session,
    row: ReviewRow,
    *,
    value: str,
    actor_id: str = "",
) -> ReviewRow:
    """Lawyer override of a cell value. Clears model pin; caller should audit."""
    row.field_value = (value or "")[:4000]
    row.pin_json = ""
    _ = actor_id
    return row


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


def export_table_xlsx(table: ReviewTable, rows: list[ReviewRow]) -> bytes:
    schema = parse_schema(table.schema_json)
    return build_review_xlsx(schema, rows_as_dicts(rows))
