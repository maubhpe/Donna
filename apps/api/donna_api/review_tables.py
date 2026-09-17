"""Review Tables — Matter-primary cited extract + optional Library compare."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session

from donna_api.extract import NOT_FOUND, extract_field, normalize_ws, pin_from_extract
from donna_api.models import Chunk, File, LibraryItem, Matter, Output, ReviewRow, ReviewTable

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
COMPARE_ROW_PREFIX = "Compare ·"
SOURCE_KIND = "source"
COMPARE_KIND = "compare"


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


def _infer_row_kind(locator: str | None) -> str:
    loc = (locator or "").strip()
    if loc.startswith(COMPARE_ROW_PREFIX) or loc.lower().startswith("compare ·"):
        return COMPARE_KIND
    return SOURCE_KIND



def _dual_sides_from_compare_value(value: str) -> dict[str, str]:
    """Recover Matter/Library quote+place from a Compare Skill answer string."""
    out: dict[str, str] = {}
    raw = value or ""
    matter = re.search(
        r"Matter:\s*(?:«(?P<quote>[^»]*)»|\(no cite\))\s*\((?P<place>[^)]*)\)",
        raw,
    )
    library = re.search(
        r"Library:\s*(?:«(?P<quote>[^»]*)»|\(no cite\))\s*\((?P<place>[^)]*)\)",
        raw,
    )
    if matter:
        out["matter_quote"] = (matter.group("quote") or "").strip()
        out["matter_place"] = (matter.group("place") or "").strip()
    if library:
        out["library_quote"] = (library.group("quote") or "").strip()
        out["library_place"] = (library.group("place") or "").strip()
    return out


def _pin_from_stored_row(r: ReviewRow) -> dict[str, Any]:
    """Rebuild a cite pin for GET/detail (rich run pins are not persisted separately)."""
    kind = _infer_row_kind(r.locator)
    pin: dict[str, Any] = {
        "file_id": r.file_id,
        "locator": r.locator or "",
        "chunk_id": None,
        "ordinal": 0,
        "start": None,
        "end": None,
        "snippet": r.field_value or "",
        "quote": r.field_value or "",
        "href": f"/v1/files/{r.file_id}/span" if r.file_id else "",
    }
    if kind == COMPARE_KIND:
        dual = _dual_sides_from_compare_value(r.field_value or "")
        pin.update(dual)
        primary = dual.get("matter_quote") or dual.get("library_quote") or ""
        if primary:
            pin["quote"] = primary
            pin["snippet"] = primary
    return pin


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
                "row_kind": _infer_row_kind(r.locator),
                "pin": _pin_from_stored_row(r),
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


def human_place_label(filename: str | None, locator: str | None) -> str:
    """User-facing place: ``file · Page N`` (no raw System locators alone)."""
    name = (filename or "").strip() or "Matter file"
    raw = (locator or "").strip()
    if not raw:
        return name
    page = re.match(r"^p\.?(\d+)$", raw, re.I)
    if page:
        return f"{name} · Page {page.group(1)}"
    slide = re.match(r"^slide\.?(\d+)$", raw, re.I)
    if slide:
        return f"{name} · Slide {slide.group(1)}"
    section = re.match(r"^c\.?(\d+)$", raw, re.I)
    if section:
        return f"{name} · Section {section.group(1)}"
    if raw.lower().startswith("library"):
        return raw if "·" in raw else f"Library · {name}"
    # Already human (contains ·) — keep; else filename · locator
    if "·" in raw or " vs " in raw.lower():
        return raw
    return f"{name} · {raw}" if raw != name else name


def _library_stub(item: LibraryItem, *, collection_name: str = "") -> Any:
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


def _resolve_library_item(db: Session, table: ReviewTable, raw_id: str) -> Any | None:
    fid = (raw_id or "").strip()
    if fid.startswith("lib:"):
        fid = fid[4:].strip()
    if not fid:
        return None
    matter = db.get(Matter, table.matter_id)
    org_id = (matter.org_id if matter is not None else "") or ""
    if not org_id:
        return None
    item = db.get(LibraryItem, fid)
    if item is None or item.org_id != org_id:
        return None
    coll_name = ""
    if item.collection_id:
        from donna_api.models import LibraryCollection

        coll = db.get(LibraryCollection, item.collection_id)
        if coll is not None:
            coll_name = (coll.name or coll.key or "").strip()
    return _library_stub(item, collection_name=coll_name)


def _resolve_matter_files(
    db: Session,
    table: ReviewTable,
    *,
    matter_file_ids: list[str] | None = None,
    file_ids: list[str] | None = None,
    primary_file_id: str | None = None,
) -> list[File]:
    """Matter Files to analyse — one source row each (Matter-primary).

    Preferred: matter_file_ids (ordered selection).
    Legacy bridges: primary_file_id alone; file_ids list; None → all matter files.
    """
    q = db.query(File).filter(File.matter_id == table.matter_id, File.deleted_at.is_(None))
    wanted: list[str] | None
    if matter_file_ids is not None:
        wanted = [fid.strip() for fid in matter_file_ids if isinstance(fid, str) and fid.strip()]
    elif (primary_file_id or "").strip():
        # Legacy single-primary → one Matter File (ignore old correlate enrich).
        wanted = [primary_file_id.strip()]
    elif file_ids is None:
        return q.order_by(File.filename).all()
    else:
        wanted = [fid.strip() for fid in file_ids if isinstance(fid, str) and fid.strip()]

    if not wanted:
        return []
    by_id = {f.id: f for f in q.filter(File.id.in_(wanted)).all()}
    return [by_id[fid] for fid in wanted if fid in by_id]


def _answers_match(a: str, b: str) -> bool:
    na = normalize_ws(a).lower()
    nb = normalize_ws(b).lower()
    if not na or not nb:
        return False
    if na == nb:
        return True
    if na in nb or nb in na:
        return True
    return False


def compare_matter_library(
    matter_hit: dict,
    library_hit: dict,
    *,
    matter_place: str,
    library_place: str,
) -> dict[str, Any]:
    """Dedicated Compare Skill result: agree / challenge / negate + dual quotes/places.

    Closed behind the scenes — User sees the verdict string, not a Tool name.
    """
    m_ok = bool(matter_hit.get("verified"))
    l_ok = bool(library_hit.get("verified"))
    m_ans = str(matter_hit.get("answer") or "").strip()
    l_ans = str(library_hit.get("answer") or "").strip()
    m_quote = str(matter_hit.get("quote") or m_ans or "").strip()
    l_quote = str(library_hit.get("quote") or l_ans or "").strip()

    if not m_ok and not l_ok:
        return {
            "verdict": None,
            "answer": NOT_FOUND,
            "verified": False,
            "quote": "",
            "matter_quote": "",
            "library_quote": "",
        }

    if m_ok and l_ok and _answers_match(m_ans, l_ans):
        verdict = "agree"
    elif m_ok and l_ok:
        # Both sides speak differently — Library challenges the Matter reading.
        # Strong lexical oppose → negate; otherwise challenge.
        m_low = normalize_ws(m_ans).lower()
        l_low = normalize_ws(l_ans).lower()
        negate_cues = ("not ", "no ", "never ", "none ", "without ", "except ")
        if any(c in l_low for c in negate_cues) and not any(c in m_low for c in negate_cues):
            verdict = "negate"
        elif any(c in m_low for c in negate_cues) and not any(c in l_low for c in negate_cues):
            verdict = "negate"
        else:
            verdict = "challenge"
    elif m_ok and not l_ok:
        # Library cannot confirm Matter claim.
        verdict = "challenge"
        l_quote = ""
    else:
        # Library speaks; Matter silent — challenge Matter completeness.
        verdict = "challenge"
        m_quote = ""

    parts = [verdict]
    if m_quote:
        parts.append(f"Matter: «{m_quote}» ({matter_place})")
    else:
        parts.append(f"Matter: (no cite) ({matter_place})")
    if l_quote:
        parts.append(f"Library: «{l_quote}» ({library_place})")
    else:
        parts.append(f"Library: (no cite) ({library_place})")
    return {
        "verdict": verdict,
        "answer": " — ".join(parts),
        "verified": bool(m_quote or l_quote),
        "quote": m_quote or l_quote,
        "matter_quote": m_quote,
        "library_quote": l_quote,
    }


def _append_cell(
    db: Session,
    *,
    table_id: str,
    file_id: str | None,
    row_index: int,
    field_key: str,
    field_value: str,
    locator: str,
    out: list[dict],
    row_kind: str,
    pin: dict | None = None,
    cite_file_id: str | None = None,
    library_item_id: str | None = None,
    verdict: str | None = None,
) -> None:
    row = ReviewRow(
        table_id=table_id,
        file_id=file_id,
        row_index=row_index,
        field_key=field_key,
        field_value=field_value,
        locator=locator[:200] if locator else "",
    )
    db.add(row)
    db.flush()
    payload: dict[str, Any] = {
        "id": row.id,
        "field_key": row.field_key,
        "field_value": row.field_value,
        "locator": row.locator,
        "file_id": file_id,
        "row_index": row_index,
        "row_kind": row_kind,
        "pin": pin
        or {
            "file_id": file_id,
            "locator": locator or "",
            "chunk_id": None,
            "ordinal": 0,
            "start": None,
            "end": None,
            "snippet": field_value or "",
            "quote": field_value or "",
            "href": f"/v1/files/{file_id}/span" if file_id else "",
        },
    }
    if cite_file_id:
        payload["cite_file_id"] = cite_file_id
    if library_item_id:
        payload["library_item_id"] = library_item_id
        payload["pin"]["library_item_id"] = library_item_id
        payload["pin"]["href"] = f"/v1/libraries/items/{library_item_id}"
    if verdict:
        payload["verdict"] = verdict
    out.append(payload)


def run_review_table(
    db: Session,
    table: ReviewTable,
    config: dict | None = None,
    file_ids: list[str] | None = None,
    *,
    matter_file_ids: list[str] | None = None,
    library_compare_by_file: dict[str, str] | None = None,
    primary_file_id: str | None = None,
    correlate_file_ids: list[str] | None = None,
    correlate_mode: str = "correlate",
) -> list[dict]:
    """Fill cells Matter-primary: 1 source row per Matter File (+ ≤1 Library-compare).

    Source columns bind Skills (Tools stay behind the scenes). Compare rows use the
    dedicated Compare Skill (agree / challenge / negate + dual-side quotes/places).

    Legacy primary_file_id / file_ids still accepted as Matter File selection.
    Old correlate enrich / intersect merge is intentionally not applied.
    """
    del config, correlate_file_ids, correlate_mode
    schema = parse_schema(table.schema_json)
    matter_files = _resolve_matter_files(
        db,
        table,
        matter_file_ids=matter_file_ids,
        file_ids=file_ids,
        primary_file_id=primary_file_id,
    )
    compare_map = {
        str(k).strip(): str(v).strip()
        for k, v in (library_compare_by_file or {}).items()
        if str(k).strip() and str(v).strip()
    }

    db.query(ReviewRow).filter(ReviewRow.table_id == table.id).delete()
    out: list[dict] = []
    row_index = 0

    for matter_file in matter_files:
        text, loc, chunk_id, ordinal = _file_text(db, matter_file.id)
        place = human_place_label(matter_file.filename, loc)
        source_locator = place

        for col in schema:
            question = _column_question(db, col)
            hit = extract_field(text, question)
            value = hit["answer"] if hit.get("verified") else NOT_FOUND
            if "(stub)" in (value or "").lower():
                value = NOT_FOUND
            cell_place = place if hit.get("verified") else place
            pin = pin_from_extract(
                file_id=matter_file.id,
                locator=cell_place,
                extracted=hit,
                filename=matter_file.filename or "",
                chunk_id=chunk_id,
                ordinal=ordinal or 0,
            )
            _append_cell(
                db,
                table_id=table.id,
                file_id=matter_file.id,
                row_index=row_index,
                field_key=col["key"],
                field_value=value,
                locator=source_locator,
                out=out,
                row_kind=SOURCE_KIND,
                pin=pin,
                cite_file_id=matter_file.id if hit.get("verified") else None,
            )
        row_index += 1

        lib_raw = compare_map.get(matter_file.id, "")
        if not lib_raw:
            continue
        lib_rec = _resolve_library_item(db, table, lib_raw)
        if lib_rec is None:
            continue
        lib_text = str(getattr(lib_rec, "_library_text", "") or "")
        lib_place = human_place_label(lib_rec.filename, "Library")
        compare_locator = f"{COMPARE_ROW_PREFIX}{matter_file.filename or 'Matter file'} vs {lib_rec.filename}"
        if len(compare_locator) > 200:
            compare_locator = compare_locator[:197] + "…"

        for col in schema:
            question = _column_question(db, col)
            m_hit = extract_field(text, question)
            l_hit = extract_field(lib_text, question)
            compared = compare_matter_library(
                m_hit,
                l_hit,
                matter_place=place,
                library_place=lib_place,
            )
            value = compared["answer"]
            m_quote = str(compared.get("matter_quote") or "")
            l_quote = str(compared.get("library_quote") or "")
            pin = {
                "file_id": matter_file.id,
                "locator": compare_locator,
                "chunk_id": None,
                "ordinal": 0,
                "start": None,
                "end": None,
                "snippet": value or "",
                "quote": m_quote or l_quote or "",
                "href": f"/v1/files/{matter_file.id}/span",
                "library_item_id": lib_rec.id,
                "verdict": compared.get("verdict"),
                "matter_quote": m_quote,
                "library_quote": l_quote,
                "matter_place": place,
                "library_place": lib_place,
            }
            _append_cell(
                db,
                table_id=table.id,
                file_id=matter_file.id,
                row_index=row_index,
                field_key=col["key"],
                field_value=value,
                locator=compare_locator,
                out=out,
                row_kind=COMPARE_KIND,
                pin=pin,
                cite_file_id=matter_file.id if m_hit.get("verified") else None,
                library_item_id=lib_rec.id,
                verdict=compared.get("verdict"),
            )
        row_index += 1

    return out


def rows_as_dicts(rows: list[ReviewRow]) -> list[dict]:
    return [
        {
            "row_index": r.row_index,
            "field_key": r.field_key,
            "field_value": r.field_value,
            "locator": r.locator or "",
            "file_id": r.file_id or "",
            "row_kind": _infer_row_kind(r.locator),
        }
        for r in rows
    ]


def export_table_xlsx(table: ReviewTable, rows: list[ReviewRow]) -> bytes:
    from openpyxl import Workbook

    schema = parse_schema(table.schema_json)
    keys = [c["key"] for c in schema]
    labels = [c["label"] for c in schema]
    grouped: dict[int, dict] = {}
    for r in rows:
        bucket = grouped.setdefault(
            int(r.row_index or 0),
            {
                "locator": r.locator or "",
                "file_id": r.file_id or "",
                "row_kind": _infer_row_kind(r.locator),
                "fields": {},
            },
        )
        if r.locator:
            bucket["locator"] = r.locator
        if r.file_id:
            bucket["file_id"] = r.file_id
        bucket["fields"][r.field_key] = r.field_value or ""
    wb = Workbook()
    ws = wb.active
    ws.title = (table.name or "Review")[:31] or "Review"
    ws.append(["Source", "Kind", "file_id", *labels])
    for idx in sorted(grouped):
        bucket = grouped[idx]
        ws.append(
            [
                bucket["locator"],
                bucket.get("row_kind") or SOURCE_KIND,
                bucket["file_id"],
                *[bucket["fields"].get(k, NOT_FOUND) for k in keys],
            ]
        )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def persist_xlsx_to_matter_outputs(
    db: Session,
    *,
    matter_id: str,
    filename: str,
    data: bytes,
    actor_id: str = "",
    config: dict | None = None,
) -> Output:
    """Write review workbook into Matter Outputs (no cite-complete gate)."""
    safe_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in (filename or "review")).strip()
    if not safe_name.lower().endswith(".xlsx"):
        safe_name = f"{safe_name or 'review'}.xlsx"
    rec = Output(
        matter_id=matter_id,
        filename=safe_name,
        mime=XLSX_MIME,
        text_body="",
        byte_size=len(data),
        created_by=actor_id or "",
    )
    db.add(rec)
    db.flush()

    object_key = ""
    conf = config or {}
    try:
        from donna_api.models import ObjectStoreConfig
        from donna_api.s3store import ObjectStoreError, put_bytes, target_from_row
        from donna_shared.egress import EgressDenied

        matter = db.get(Matter, matter_id)
        org_id = (matter.org_id if matter is not None else "") or ""
        store = None
        if org_id:
            store = (
                db.query(ObjectStoreConfig)
                .filter(ObjectStoreConfig.org_id == org_id, ObjectStoreConfig.is_active.is_(True))
                .first()
            )
        target = target_from_row(store, conf)
        key = f"{matter_id}/outputs/{rec.id}/{safe_name}"
        object_key = put_bytes(target, conf, key, data, XLSX_MIME)
    except Exception:
        object_key = ""

    if not object_key:
        root = Path(str((conf.get("paths") or {}).get("data") or "./data"))
        if not root.is_absolute():
            root = Path.cwd() / root
        dest = root / "outputs" / matter_id / rec.id / safe_name
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            object_key = "local:" + str(dest)
        except OSError:
            object_key = ""

    if object_key:
        rec.object_key = object_key
    rec.byte_size = len(data)
    rec.mime = XLSX_MIME
    rec.filename = safe_name
    db.flush()
    return rec
