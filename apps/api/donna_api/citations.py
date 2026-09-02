"""Vault citation pins. Postgres chunks only; no new sockets or HTTP."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from donna_api.models import Chunk, File


def _opt_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def pin_dict(
    *,
    file_id: str | None = None,
    chunk_id: str | None = None,
    ordinal: int = 0,
    locator: str = "",
    filename: str = "",
    start: int | None = None,
    end: int | None = None,
    snippet: str = "",
    source: str = "",
    score: float | None = None,
) -> dict[str, Any]:
    snippet = (snippet or "")[:400]
    pin: dict[str, Any] = {
        "file_id": file_id or None,
        "chunk_id": chunk_id or None,
        "ordinal": int(ordinal or 0),
        "locator": locator or "",
        "filename": filename or "",
        "start": _opt_int(start),
        "end": _opt_int(end),
        "snippet": snippet,
        "quote": snippet,
    }
    if source:
        pin["source"] = source
    if score is not None:
        pin["score"] = float(score)
    return pin


def pin_from_chunk(
    chunk: Chunk,
    filename: str = "",
    snippet: str | None = None,
    source: str = "",
) -> dict[str, Any]:
    text = chunk.text or ""
    start = getattr(chunk, "char_start", None)
    end = getattr(chunk, "char_end", None)
    snip = snippet if snippet is not None else text[:400]
    return pin_dict(
        file_id=chunk.file_id,
        chunk_id=chunk.id,
        ordinal=chunk.ordinal or 0,
        locator=chunk.locator or "",
        filename=filename,
        start=start,
        end=end,
        snippet=snip,
        source=source,
    )


def pin_from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    snippet = hit.get("snippet") or hit.get("quote") or ""
    pin = pin_dict(
        file_id=hit.get("file_id"),
        chunk_id=hit.get("chunk_id"),
        ordinal=hit.get("ordinal") or 0,
        locator=hit.get("locator") or "",
        filename=hit.get("filename") or "",
        start=hit.get("start") if "start" in hit else hit.get("char_start"),
        end=hit.get("end") if "end" in hit else hit.get("char_end"),
        snippet=snippet,
        source=str(hit.get("source") or ""),
        score=hit.get("score"),
    )
    merged = dict(hit)
    merged.update(pin)
    return merged


def lookup_chunk(
    db: Session,
    *,
    matter_id: str | None = None,
    file_id: str | None = None,
    chunk_id: str | None = None,
    ordinal: int | None = None,
    locator: str | None = None,
) -> Chunk | None:
    if chunk_id:
        ch = db.get(Chunk, chunk_id)
        if ch is not None and (not matter_id or ch.matter_id == matter_id):
            if not file_id or ch.file_id == file_id:
                return ch
    if not file_id:
        return None
    q = db.query(Chunk).filter(Chunk.file_id == file_id)
    if matter_id:
        q = q.filter(Chunk.matter_id == matter_id)
    if locator:
        row = q.filter(Chunk.locator == locator).first()
        if row is not None:
            return row
    if ordinal is not None:
        row = q.filter(Chunk.ordinal == int(ordinal)).first()
        if row is not None:
            return row
    return None


def enrich_hits(db: Session, hits: list[dict], matter_id: str | None = None) -> list[dict]:
    """Fill pin fields from local chunks. Never opens sockets."""
    out: list[dict] = []
    for hit in hits:
        pin = pin_from_hit(hit)
        needs = not pin.get("chunk_id") or pin.get("start") is None
        if pin.get("file_id") and needs:
            ch = lookup_chunk(
                db,
                matter_id=matter_id,
                file_id=pin.get("file_id"),
                chunk_id=pin.get("chunk_id"),
                ordinal=pin.get("ordinal"),
                locator=pin.get("locator") or None,
            )
            if ch is not None:
                f = db.get(File, ch.file_id)
                filled = pin_from_chunk(
                    ch,
                    filename=pin.get("filename") or (f.filename if f else ""),
                    snippet=pin.get("snippet") or None,
                    source=str(pin.get("source") or ""),
                )
                if pin.get("score") is not None:
                    filled["score"] = pin["score"]
                pin = {**hit, **filled}
        out.append(pin)
    return out


def emit_cite(
    db: Session,
    *,
    matter_id: str,
    file_id: str = "",
    chunk_id: str = "",
    filename: str = "",
    locator: str = "",
    quote: str = "",
    ordinal: int | None = None,
    start: int | None = None,
    end: int | None = None,
) -> dict[str, Any]:
    """Closed cite tool. Local vault rows only; no HTTP."""
    rec = None
    if file_id:
        rec = db.get(File, file_id)
        if rec is not None and rec.deleted_at is not None:
            rec = None
        if rec is not None and rec.matter_id != matter_id:
            rec = None
    if rec is None and filename:
        rec = (
            db.query(File)
            .filter(
                File.matter_id == matter_id,
                File.filename == filename,
                File.deleted_at.is_(None),
            )
            .first()
        )
    fid = rec.id if rec else (file_id or None)
    ch = lookup_chunk(
        db,
        matter_id=matter_id,
        file_id=fid,
        chunk_id=chunk_id or None,
        ordinal=ordinal,
        locator=locator or None,
    )
    if ch is not None:
        f = rec or db.get(File, ch.file_id)
        pin = pin_from_chunk(
            ch,
            filename=filename or (f.filename if f else ""),
            snippet=quote or None,
            source="cite",
        )
        if start is not None:
            pin["start"] = _opt_int(start)
        if end is not None:
            pin["end"] = _opt_int(end)
        return pin
    return pin_dict(
        file_id=fid,
        chunk_id=chunk_id or None,
        ordinal=int(ordinal or 0),
        locator=locator,
        filename=filename or (rec.filename if rec else ""),
        start=start,
        end=end,
        snippet=quote,
        source="cite",
    )


def slice_span(text: str, start: int | None, end: int | None) -> tuple[str, int | None, int | None]:
    raw = text or ""
    s = _opt_int(start)
    e = _opt_int(end)
    if s is None or e is None or s < 0 or e < s:
        return raw, None, None
    if e <= len(raw) and s <= len(raw):
        return raw[s:e], s, e
    return raw, None, None


def resolve_span(
    db: Session,
    *,
    file_id: str,
    matter_id: str | None = None,
    chunk_id: str | None = None,
    ordinal: int | None = None,
    locator: str | None = None,
    start: int | None = None,
    end: int | None = None,
) -> dict[str, Any] | None:
    """Read a pin span from Postgres chunks. Does not call object storage."""
    rec = db.get(File, file_id)
    if rec is None or rec.deleted_at is not None:
        return None
    if matter_id and rec.matter_id != matter_id:
        return None
    ch = lookup_chunk(
        db,
        matter_id=rec.matter_id,
        file_id=rec.id,
        chunk_id=chunk_id,
        ordinal=ordinal,
        locator=locator,
    )
    if ch is None:
        return {
            "file_id": rec.id,
            "filename": rec.filename,
            "chunk_id": None,
            "ordinal": int(ordinal or 0),
            "locator": locator or "",
            "start": _opt_int(start),
            "end": _opt_int(end),
            "span": "",
            "text": "",
            "pin": pin_dict(
                file_id=rec.id,
                ordinal=int(ordinal or 0),
                locator=locator or "",
                filename=rec.filename,
                start=start,
                end=end,
            ),
        }
    span, s, e = slice_span(ch.text or "", start, end)
    pin = pin_from_chunk(ch, filename=rec.filename, snippet=span or None)
    if s is not None:
        pin["start"] = s
        pin["end"] = e
    return {
        "file_id": rec.id,
        "filename": rec.filename,
        "chunk_id": ch.id,
        "ordinal": ch.ordinal,
        "locator": ch.locator,
        "start": pin.get("start") if s is None else s,
        "end": pin.get("end") if e is None else e,
        "span": span,
        "text": ch.text or "",
        "pin": pin,
    }


def citation_row_values(pin: dict[str, Any]) -> dict[str, Any]:
    return {
        "file_id": pin.get("file_id") or None,
        "filename": pin.get("filename") or "",
        "locator": pin.get("locator") or "",
        "quote": pin.get("snippet") or pin.get("quote") or "",
        "chunk_id": pin.get("chunk_id") or None,
        "ordinal": int(pin.get("ordinal") or 0),
        "start_char": _opt_int(pin.get("start")),
        "end_char": _opt_int(pin.get("end")),
    }


def pin_from_citation(row: Any) -> dict[str, Any]:
    return pin_dict(
        file_id=getattr(row, "file_id", None),
        chunk_id=getattr(row, "chunk_id", None),
        ordinal=getattr(row, "ordinal", 0) or 0,
        locator=getattr(row, "locator", "") or "",
        filename=getattr(row, "filename", "") or "",
        start=getattr(row, "start_char", None),
        end=getattr(row, "end_char", None),
        snippet=getattr(row, "quote", "") or "",
    )


def pin_href(matter_id: str, pin: dict[str, Any]) -> str:
    fid = pin.get("file_id") or ""
    parts = [f"/matters/{matter_id}?tab=files&file={fid}"]
    if pin.get("chunk_id"):
        parts.append(f"chunk={pin['chunk_id']}")
    parts.append(f"ordinal={int(pin.get('ordinal') or 0)}")
    if pin.get("locator"):
        parts.append("locator=" + str(pin["locator"]))
    if pin.get("start") is not None:
        parts.append(f"start={pin['start']}")
    if pin.get("end") is not None:
        parts.append(f"end={pin['end']}")
    return "&".join(parts)
