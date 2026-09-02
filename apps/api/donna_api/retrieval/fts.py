from __future__ import annotations

import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from donna_api.models import Chunk, File


def index_chunk_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").lower()).strip()


def _hit(
    *,
    chunk_id: str,
    file_id: str,
    filename: str,
    locator: str,
    ordinal: int,
    quote: str,
    score: float,
    source: str = "fts",
    start=None,
    end=None,
) -> dict:
    snippet = (quote or "")[:400]
    return {
        "chunk_id": chunk_id,
        "file_id": file_id,
        "filename": filename or "",
        "locator": locator or "",
        "ordinal": int(ordinal or 0),
        "quote": snippet,
        "snippet": snippet,
        "start": None if start is None else int(start),
        "end": None if end is None else int(end),
        "score": float(score or 0),
        "source": source,
    }


def _pg_fts(db: Session, matter_id: str, q: str, limit: int, use_trgm: bool) -> list[dict]:
    if use_trgm:
        sql = """
                SELECT c.id, c.file_id, c.locator, c.ordinal, c.text, c.char_start, c.char_end, f.filename,
                       ts_rank(to_tsvector('simple', c.text), plainto_tsquery('simple', :q)) AS rank,
                       similarity(c.text, :q) AS trigram
                FROM chunks c
                JOIN files f ON f.id = c.file_id
                WHERE c.matter_id = :m AND f.deleted_at IS NULL
                  AND (
                    to_tsvector('simple', c.text) @@ plainto_tsquery('simple', :q)
                    OR similarity(c.text, :q) > 0.08
                  )
                ORDER BY (ts_rank(to_tsvector('simple', c.text), plainto_tsquery('simple', :q))
                          + similarity(c.text, :q)) DESC
                LIMIT :k
                """
    else:
        sql = """
                SELECT c.id, c.file_id, c.locator, c.ordinal, c.text, c.char_start, c.char_end, f.filename,
                       ts_rank(to_tsvector('simple', c.text), plainto_tsquery('simple', :q)) AS rank
                FROM chunks c
                JOIN files f ON f.id = c.file_id
                WHERE c.matter_id = :m AND f.deleted_at IS NULL
                  AND to_tsvector('simple', c.text) @@ plainto_tsquery('simple', :q)
                ORDER BY rank DESC
                LIMIT :k
                """
    rows = db.execute(text(sql), {"m": matter_id, "q": q, "k": limit}).mappings().all()
    out = []
    for r in rows:
        rank = float(r.get("rank") or 0)
        trigram = float(r.get("trigram") or 0) if use_trgm else 0.0
        out.append(
            _hit(
                chunk_id=r["id"],
                file_id=r["file_id"],
                filename=r.get("filename") or "",
                locator=r["locator"],
                ordinal=r.get("ordinal") or 0,
                quote=r["text"] or "",
                score=rank + trigram,
                start=r.get("char_start"),
                end=r.get("char_end"),
            )
        )
    return out


def _sqlite_fts(db: Session, matter_id: str, q: str, limit: int) -> list[dict]:
    tokens = [t for t in re.split(r"\W+", q.lower()) if t]
    chunks = (
        db.query(Chunk)
        .join(File, File.id == Chunk.file_id)
        .filter(Chunk.matter_id == matter_id, File.deleted_at.is_(None))
        .all()
    )
    scored: list[tuple[float, Chunk]] = []
    for ch in chunks:
        hay = ch.tsv or index_chunk_text(ch.text)
        score = sum(1.0 for t in tokens if t in hay)
        if score:
            scored.append((score, ch))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for score, ch in scored[:limit]:
        f = db.get(File, ch.file_id)
        out.append(
            _hit(
                chunk_id=ch.id,
                file_id=ch.file_id,
                filename=f.filename if f else "",
                locator=ch.locator,
                ordinal=ch.ordinal,
                quote=ch.text or "",
                score=score,
                start=getattr(ch, "char_start", None),
                end=getattr(ch, "char_end", None),
            )
        )
    return out


def fts_search(db: Session, matter_id: str, query: str, limit: int = 8) -> list[dict]:
    q = (query or "").strip()
    if not q:
        return []
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        use_trgm = False
        try:
            with db.begin_nested():
                row = db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")).first()
                use_trgm = row is not None
        except Exception:
            use_trgm = False
        try:
            with db.begin_nested():
                return _pg_fts(db, matter_id, q, limit, use_trgm=use_trgm)
        except Exception:
            try:
                with db.begin_nested():
                    return _pg_fts(db, matter_id, q, limit, use_trgm=False)
            except Exception:
                return _sqlite_fts(db, matter_id, q, limit)
    return _sqlite_fts(db, matter_id, q, limit)


def rrf_merge(a: list[dict], b: list[dict], k: int = 8, rrf_k: int = 60) -> list[dict]:
    scores: dict[str, float] = {}
    items: dict[str, dict] = {}
    for rank, hit in enumerate(a):
        key = hit.get("chunk_id") or f"{hit.get('file_id')}:{hit.get('locator')}:{hit.get('ordinal')}"
        scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank + 1)
        items[key] = hit
    for rank, hit in enumerate(b):
        key = hit.get("chunk_id") or f"{hit.get('file_id')}:{hit.get('locator')}:{hit.get('ordinal')}"
        scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank + 1)
        items.setdefault(key, hit)
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    out = []
    for key, score in ordered[:k]:
        item = dict(items[key])
        item["score"] = score
        item["source"] = "hybrid"
        out.append(item)
    return out
