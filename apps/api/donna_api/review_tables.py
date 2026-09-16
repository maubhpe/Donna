"""Tabular review. Columns = questions, rows = documents. No stub cells."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session

from donna_api.docx_export import build_review_csv
from donna_api.extract import NOT_FOUND, extract_field, pin_from_extract
from donna_api.models import Chunk, File, LibraryItem, Matter, ReviewRow, ReviewTable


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


def _library_correlate_stub(item: LibraryItem, *, collection_name: str = "") -> Any:
    """Matter-shaped stand-in so extract/pin can cite a Library shelf item."""
    label = (item.filename or "").strip() or (item.title or "").strip() or "library-item"
    if collection_name:
        label = f"{collection_name} · {label}"
    return SimpleNamespace(
        id=item.id,
        filename=label,
        matter_id=None,
        _donna_kind="library",
        _library_text=(item.body_text or item.summary or item.title or ""),
    )


def _resolve_library_correlates(
    db: Session,
    table: ReviewTable,
    corr_ids: list[str],
) -> list[Any]:
    """Resolve lib:<id> / bare LibraryItem ids that belong to the matter org."""
    matter = db.get(Matter, table.matter_id)
    org_id = (matter.org_id if matter is not None else "") or ""
    if not org_id:
        return []
    out: list[Any] = []
    seen: set[str] = set()
    for raw in corr_ids:
        fid = raw.strip()
        if fid.startswith("lib:"):
            fid = fid[4:].strip()
        if not fid or fid in seen:
            continue
        # Prefer explicit lib: prefix; also accept bare ids that match a LibraryItem
        # only when the raw token started with lib: OR no matter File claimed it.
        item = db.get(LibraryItem, fid)
        if item is None or item.org_id != org_id:
            continue
        seen.add(fid)
        coll_name = ""
        if item.collection_id:
            from donna_api.models import LibraryCollection

            coll = db.get(LibraryCollection, item.collection_id)
            if coll is not None:
                coll_name = (coll.name or coll.key or "").strip()
        out.append(_library_correlate_stub(item, collection_name=coll_name))
    return out


def _resolve_primary_and_correlate(
    db: Session,
    table: ReviewTable,
    *,
    primary_file_id: str | None = None,
    correlate_file_ids: list[str] | None = None,
    file_ids: list[str] | None = None,
) -> tuple[File | None, list[Any]]:
    """F2: one primary matter file + optional correlate (matter File and/or Library).

    Legacy bridges:
    - file_ids=[a,b,…] → primary=a, correlate=b…
    - file_ids=None (all matter files) → first by filename is primary, rest correlate
    - file_ids=[] → no primary

    Library correlate ids may be ``lib:<library_item_id>`` (preferred) or a bare
    LibraryItem id when it does not collide with a matter file id.
    """
    q = db.query(File).filter(File.matter_id == table.matter_id, File.deleted_at.is_(None))
    primary_id = (primary_file_id or "").strip() or None
    corr_ids = [
        fid.strip()
        for fid in (correlate_file_ids or [])
        if isinstance(fid, str) and fid.strip() and fid.strip() != primary_id
    ]

    if primary_id is None:
        if file_ids is None:
            ordered = q.order_by(File.filename).all()
            if not ordered:
                return None, []
            return ordered[0], list(ordered[1:])
        wanted = [fid for fid in file_ids if isinstance(fid, str) and fid.strip()]
        if not wanted:
            return None, []
        by_id = {f.id: f for f in q.filter(File.id.in_(wanted)).all()}
        ordered = [by_id[fid] for fid in wanted if fid in by_id]
        if not ordered:
            return None, []
        return ordered[0], list(ordered[1:])

    primary = q.filter(File.id == primary_id).first()
    if primary is None:
        return None, []
    if not corr_ids:
        return primary, []

    matter_ids = [fid for fid in corr_ids if not fid.startswith("lib:")]
    lib_raw = [fid for fid in corr_ids if fid.startswith("lib:")]
    by_id = {f.id: f for f in q.filter(File.id.in_(matter_ids)).all()} if matter_ids else {}
    correlate: list[Any] = []
    leftover_for_lib: list[str] = list(lib_raw)
    for fid in matter_ids:
        if fid in by_id:
            correlate.append(by_id[fid])
        else:
            # Not a matter file — try as library item id (compat)
            leftover_for_lib.append(fid)
    correlate.extend(_resolve_library_correlates(db, table, leftover_for_lib))
    return primary, correlate


def _extract_primary_or_correlate(
    db: Session,
    col: dict[str, str],
    *,
    primary: File,
    primary_text: str,
    primary_meta: tuple[str, str | None, int],
    correlate: list[tuple[Any, str, tuple[str, str | None, int]]],
    mode: str = "correlate",
) -> tuple[dict, File, tuple[str, str | None, int], str]:
    """Answer from primary; optional files INTERSECT or CORRELATE (enrich).

    correlate (default): prefer a verified primary hit; else enrich from correlate files.
    intersect: require a verified hit in the primary AND in at least one correlate file
    (when correlate files are selected). Value cites the primary span.
    """
    question = _column_question(db, col)
    hit = extract_field(primary_text, question)
    mode_norm = (mode or "correlate").strip().lower()
    if mode_norm not in {"correlate", "intersect"}:
        mode_norm = "correlate"

    if mode_norm == "intersect" and correlate:
        if not hit.get("verified"):
            return {
                "answer": NOT_FOUND,
                "quote": "",
                "start": None,
                "end": None,
                "verified": False,
            }, primary, primary_meta, "primary"
        for rec, text, meta in correlate:
            corr_hit = extract_field(text, question)
            if corr_hit.get("verified"):
                return hit, primary, primary_meta, "intersect"
        return {
            "answer": NOT_FOUND,
            "quote": "",
            "start": None,
            "end": None,
            "verified": False,
        }, primary, primary_meta, "primary"

    if hit.get("verified"):
        return hit, primary, primary_meta, "primary"
    for rec, text, meta in correlate:
        corr_hit = extract_field(text, question)
        if corr_hit.get("verified"):
            return corr_hit, rec, meta, "correlate"
    return hit, primary, primary_meta, "primary"


def run_review_table(
    db: Session,
    table: ReviewTable,
    config: dict | None = None,
    file_ids: list[str] | None = None,
    *,
    primary_file_id: str | None = None,
    correlate_file_ids: list[str] | None = None,
    correlate_mode: str = "correlate",
) -> list[dict]:
    """Fill cells for ONE primary file; optional files INTERSECT or CORRELATE.

    Never calls a model host. Citations stay verify_span-backed (quote file may be
    a correlate when the primary has no verified span).

    Legacy: file_ids / all-files still accepted but collapse to primary+correlate
    (first file primary, remainder correlate) — not one grid row per file.
    """
    del config
    mode = (correlate_mode or "correlate").strip().lower()
    if mode not in {"correlate", "intersect"}:
        mode = "correlate"
    schema = parse_schema(table.schema_json)
    primary, correlate_files = _resolve_primary_and_correlate(
        db,
        table,
        primary_file_id=primary_file_id,
        correlate_file_ids=correlate_file_ids,
        file_ids=file_ids,
    )
    db.query(ReviewRow).filter(ReviewRow.table_id == table.id).delete()
    out: list[dict] = []
    if primary is None:
        return out

    primary_text, primary_loc, primary_chunk, primary_ord = _file_text(db, primary.id)
    primary_meta = (primary_loc, primary_chunk, primary_ord)
    correlate: list[tuple[Any, str, tuple[str, str | None, int]]] = []
    for rec in correlate_files:
        if getattr(rec, "_donna_kind", None) == "library":
            text = str(getattr(rec, "_library_text", "") or "")
            loc = f"Library · {rec.filename}"
            correlate.append((rec, text, (loc, None, 0)))
        else:
            text, loc, chunk_id, ordinal = _file_text(db, rec.id)
            correlate.append((rec, text, (loc, chunk_id, ordinal)))

    for col in schema:
        hit, cite_rec, cite_meta, source_kind = _extract_primary_or_correlate(
            db,
            col,
            primary=primary,
            primary_text=primary_text,
            primary_meta=primary_meta,
            correlate=correlate,
            mode=mode,
        )
        value = hit["answer"] if hit.get("verified") else NOT_FOUND
        if "(stub)" in (value or "").lower():
            value = NOT_FOUND
        cite_loc, cite_chunk, cite_ord = cite_meta
        if source_kind == "correlate" and hit.get("verified"):
            locator = f"{primary.filename or primary_loc} · via {cite_rec.filename or cite_loc}"
        elif source_kind == "intersect" and hit.get("verified"):
            locator = f"{primary.filename or primary_loc} · intersect"
        else:
            locator = primary.filename or primary_loc
        row = ReviewRow(
            table_id=table.id,
            file_id=primary.id,
            row_index=0,
            field_key=col["key"],
            field_value=value,
            locator=locator,
        )
        db.add(row)
        db.flush()
        cite_is_library = getattr(cite_rec, "_donna_kind", None) == "library"
        pin = pin_from_extract(
            file_id=None if cite_is_library else cite_rec.id,
            locator=locator,
            extracted=hit,
            filename=cite_rec.filename or "",
            chunk_id=None if cite_is_library else cite_chunk,
            ordinal=0 if cite_is_library else (cite_ord or 0),
        )
        if cite_is_library:
            pin["library_item_id"] = cite_rec.id
            pin["href"] = f"/v1/libraries/items/{cite_rec.id}"
        out.append(
            {
                "id": row.id,
                "field_key": row.field_key,
                "field_value": row.field_value,
                "locator": row.locator,
                "file_id": primary.id,
                "cite_file_id": cite_rec.id,
                "source_kind": source_kind,
                "row_index": 0,
                "pin": pin,
            }
        )
    return out



# In-process generation leases (Donna-owned). Concurrent fills with a stale lease skip writes.
_FILL_LEASES: dict[str, str] = {}


def begin_tabular_lease(table_id: str, lease_id: str) -> str:
    """Stamp the table so a newer Fill does not get overwritten by an older run."""
    lease = (lease_id or "").strip() or f"lease-{table_id}"
    _FILL_LEASES[table_id] = lease
    return lease


def _lease_active(table_id: str, lease_id: str | None) -> bool:
    if not lease_id:
        return True
    current = _FILL_LEASES.get(table_id)
    if current is None:
        return True
    return current == lease_id


def _cell_is_done(value: str | None) -> bool:
    """Done = stored answer present (including verified 'not found'). Empty = outstanding."""
    return bool((value or "").strip())


def _build_correlate_texts(
    db: Session, correlate_files: list[Any]
) -> list[tuple[Any, str, tuple[str, str | None, int]]]:
    correlate: list[tuple[Any, str, tuple[str, str | None, int]]] = []
    for rec in correlate_files:
        if getattr(rec, "_donna_kind", None) == "library":
            text = str(getattr(rec, "_library_text", "") or "")
            loc = f"Library · {rec.filename}"
            correlate.append((rec, text, (loc, None, 0)))
        else:
            text, loc, chunk_id, ordinal = _file_text(db, rec.id)
            correlate.append((rec, text, (loc, chunk_id, ordinal)))
    return correlate


def run_tabular_fill(
    db: Session,
    table: ReviewTable,
    *,
    row_file_ids: list[str],
    correlate_file_ids: list[str] | None = None,
    correlate_mode: str = "correlate",
    column_keys: list[str] | None = None,
    outstanding_only: bool = True,
    lease_id: str | None = None,
    claim_lease: bool = True,
    config: dict | None = None,
) -> list[dict]:
    """CH3b: documents as rows, questions as columns. Local extract + verify_span only.

    Idempotent when outstanding_only: skips cells that already have a stored answer.
    Generation lease: if lease_id is set and another Fill stamped a newer lease, skip writes.
    Does not wipe unrelated rows (unlike single-primary run_review_table).
    """
    del config
    mode = (correlate_mode or "correlate").strip().lower()
    if mode not in {"correlate", "intersect"}:
        mode = "correlate"
    schema = parse_schema(table.schema_json)
    if column_keys:
        wanted = {k.strip() for k in column_keys if isinstance(k, str) and k.strip()}
        schema = [c for c in schema if c["key"] in wanted] or schema

    # Claim on entry (default). Tests / reconnect can pass claim_lease=False to only check.
    if lease_id and claim_lease:
        begin_tabular_lease(table.id, lease_id)
    lease = (lease_id or "").strip() or None

    # Stable row_index by order of row_file_ids (matter files only — Library is correlate).
    q = db.query(File).filter(File.matter_id == table.matter_id, File.deleted_at.is_(None))
    wanted_ids = [fid.strip() for fid in row_file_ids if isinstance(fid, str) and fid.strip()]
    by_id = {f.id: f for f in q.filter(File.id.in_(wanted_ids)).all()} if wanted_ids else {}
    primaries = [by_id[fid] for fid in wanted_ids if fid in by_id]
    if not primaries:
        return []

    corr_ids = [
        fid.strip()
        for fid in (correlate_file_ids or [])
        if isinstance(fid, str) and fid.strip() and fid.strip() not in {p.id for p in primaries}
    ]
    # Resolve correlate once against the first primary for library/matter lookup.
    _, correlate_files = _resolve_primary_and_correlate(
        db,
        table,
        primary_file_id=primaries[0].id,
        correlate_file_ids=corr_ids,
        file_ids=None,
    )
    correlate = _build_correlate_texts(db, correlate_files)

    existing = (
        db.query(ReviewRow)
        .filter(ReviewRow.table_id == table.id)
        .all()
    )
    # Map (file_id, field_key) → row for upsert / skip-done
    by_cell: dict[tuple[str, str], ReviewRow] = {}
    for r in existing:
        if r.file_id and r.field_key:
            by_cell[(r.file_id, r.field_key)] = r

    out: list[dict] = []
    for row_index, primary in enumerate(primaries):
        if not _lease_active(table.id, lease):
            break
        primary_text, primary_loc, primary_chunk, primary_ord = _file_text(db, primary.id)
        primary_meta = (primary_loc, primary_chunk, primary_ord)
        # Drop correlate entries that are this primary (avoid self-correlate)
        row_correlate = [(r, t, m) for r, t, m in correlate if getattr(r, "id", None) != primary.id]

        for col in schema:
            if not _lease_active(table.id, lease):
                break
            key = col["key"]
            prior = by_cell.get((primary.id, key))
            if outstanding_only and prior is not None and _cell_is_done(prior.field_value):
                # Surface existing done cell without rewriting
                out.append(
                    {
                        "id": prior.id,
                        "field_key": prior.field_key,
                        "field_value": prior.field_value,
                        "locator": prior.locator,
                        "file_id": primary.id,
                        "row_index": row_index,
                        "skipped": True,
                        "status": "done",
                        "pin": {
                            "file_id": primary.id,
                            "locator": prior.locator or "",
                            "quote": prior.field_value or "",
                            "snippet": prior.field_value or "",
                            "href": f"/v1/files/{primary.id}/span",
                        },
                    }
                )
                continue

            hit, cite_rec, cite_meta, source_kind = _extract_primary_or_correlate(
                db,
                col,
                primary=primary,
                primary_text=primary_text,
                primary_meta=primary_meta,
                correlate=row_correlate,
                mode=mode,
            )
            if not _lease_active(table.id, lease):
                break

            value = hit["answer"] if hit.get("verified") else NOT_FOUND
            if "(stub)" in (value or "").lower():
                value = NOT_FOUND
            cite_loc, cite_chunk, cite_ord = cite_meta
            if source_kind == "correlate" and hit.get("verified"):
                locator = f"{primary.filename or primary_loc} · via {cite_rec.filename or cite_loc}"
            elif source_kind == "intersect" and hit.get("verified"):
                locator = f"{primary.filename or primary_loc} · intersect"
            else:
                locator = primary.filename or primary_loc

            if prior is not None:
                prior.field_value = value
                prior.locator = locator
                prior.row_index = row_index
                prior.file_id = primary.id
                row = prior
            else:
                row = ReviewRow(
                    table_id=table.id,
                    file_id=primary.id,
                    row_index=row_index,
                    field_key=key,
                    field_value=value,
                    locator=locator,
                )
                db.add(row)
                db.flush()
                by_cell[(primary.id, key)] = row

            cite_is_library = getattr(cite_rec, "_donna_kind", None) == "library"
            pin = pin_from_extract(
                file_id=None if cite_is_library else cite_rec.id,
                locator=locator,
                extracted=hit,
                filename=cite_rec.filename or "",
                chunk_id=None if cite_is_library else cite_chunk,
                ordinal=0 if cite_is_library else (cite_ord or 0),
            )
            if cite_is_library:
                pin["library_item_id"] = cite_rec.id
                pin["href"] = f"/v1/libraries/items/{cite_rec.id}"
            # Never invent pins: only expose quote when verify_span backed
            if not hit.get("verified"):
                pin["quote"] = ""
                pin["snippet"] = ""
                pin["start"] = None
                pin["end"] = None
                pin["char_span"] = [None, None]

            out.append(
                {
                    "id": row.id,
                    "field_key": row.field_key,
                    "field_value": row.field_value,
                    "locator": row.locator,
                    "file_id": primary.id,
                    "cite_file_id": cite_rec.id,
                    "source_kind": source_kind,
                    "row_index": row_index,
                    "skipped": False,
                    "status": "done" if hit.get("verified") else "done",
                    "verified": bool(hit.get("verified")),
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
