"""Libraries RAG: chunk+index on human Approve; retrieve only when Library on.

FTS over library_chunks works without GPU. Vector upsert is best-effort when
inference/embed is configured (same fail-closed path as vault maybe_index_vectors).
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from donna_api.ingest.legacy import window_chunks
from donna_api.models import LibraryChunk, LibraryCollection, LibraryItem
from donna_api.retrieval.fts import index_chunk_text

_WINDOW = 1200


def index_library_item(db: Session, item: LibraryItem, *, config: dict | None = None) -> list[LibraryChunk]:
    """Chunk body_text, persist LibraryChunk rows, mark rag_indexed. Idempotent re-index."""
    # Drop prior chunks if re-indexing
    db.query(LibraryChunk).filter(LibraryChunk.library_item_id == item.id).delete()
    body = (item.body_text or item.summary or "").strip()
    pieces = window_chunks(body, size=_WINDOW) if body else []
    rows: list[LibraryChunk] = []
    for i, piece in enumerate(pieces):
        text = (piece.text or "").strip()
        if not text:
            continue
        row = LibraryChunk(
            org_id=item.org_id,
            library_item_id=item.id,
            ordinal=i,
            locator=piece.locator or f"lib.{i + 1}",
            text=text,
            tsv=index_chunk_text(text),
            char_start=piece.char_start,
            char_end=piece.char_end,
        )
        db.add(row)
        rows.append(row)
    item.rag_indexed = True
    db.flush()
    _maybe_embed_library(db, config or {}, item, rows)
    return rows


def _maybe_embed_library(
    db: Session,
    config: dict,
    item: LibraryItem,
    chunks: list[LibraryChunk],
) -> None:
    """Best-effort vector upsert into Qdrant with source=library. Never blocks approve."""
    if not chunks:
        return
    try:
        from donna_api.retrieve import _active_vector_row, _embed_cfg, resolve_vector_url
        from donna_api.retrieval import get_vector_driver
        from donna_shared.egress import EgressDenied
        from donna_shared.inference import InferenceNotConfigured

        row = _active_vector_row(db)
        url = resolve_vector_url(row, config)
        embed_url, embed_model, api_key = _embed_cfg(config)
        if not url or not embed_url or not embed_model:
            return
        from donna_api.llm import embed_texts

        texts = [c.text or "" for c in chunks]
        vectors = embed_texts(config, embed_url, api_key, embed_model, texts)
        if not vectors or len(vectors) != len(chunks):
            return
        driver = get_vector_driver(row, config)
        dim = len(vectors[0]) if vectors[0] else 0
        if dim:
            driver.ensure_collection(dim)
        ids = [f"lib:{c.id}" for c in chunks]
        payloads = []
        for c in chunks:
            payloads.append(
                {
                    "chunk_id": c.id,
                    "file_id": "",
                    "filename": item.title or "library",
                    "locator": c.locator,
                    "ordinal": c.ordinal,
                    "text": (c.text or "")[:400],
                    "matter_id": "",
                    "org_id": item.org_id,
                    "library_item_id": item.id,
                    "source": "library",
                    "char_start": c.char_start,
                    "char_end": c.char_end,
                }
            )
        driver.upsert(ids, vectors, payloads)
    except Exception:
        return


def library_fts_search(db: Session, org_id: str, query: str, limit: int = 8) -> list[dict]:
    """Token FTS over indexed library chunks for this org. No GPU required."""
    q = (query or "").strip()
    if not q:
        return []
    tokens = [t for t in re.split(r"\W+", q.lower()) if t]
    if not tokens:
        return []
    chunks = (
        db.query(LibraryChunk, LibraryItem, LibraryCollection)
        .join(LibraryItem, LibraryItem.id == LibraryChunk.library_item_id)
        .join(LibraryCollection, LibraryCollection.id == LibraryItem.collection_id)
        .filter(
            LibraryChunk.org_id == org_id,
            LibraryItem.rag_indexed.is_(True),
        )
        .all()
    )
    scored: list[tuple[float, LibraryChunk, LibraryItem, LibraryCollection]] = []
    for ch, item, coll in chunks:
        hay = ch.tsv or index_chunk_text(ch.text)
        score = sum(1.0 for t in tokens if t in hay)
        if score:
            scored.append((score, ch, item, coll))
    scored.sort(key=lambda x: x[0], reverse=True)
    out: list[dict] = []
    for score, ch, item, coll in scored[: max(1, min(limit, 50))]:
        snippet = (ch.text or "")[:400]
        out.append(
            {
                "chunk_id": ch.id,
                "file_id": "",
                "filename": item.title or coll.name or "library",
                "locator": ch.locator or "",
                "ordinal": int(ch.ordinal or 0),
                "quote": snippet,
                "snippet": snippet,
                "start": ch.char_start,
                "end": ch.char_end,
                "score": float(score),
                "source": "library",
                "library_item_id": item.id,
                "collection_key": coll.key,
            }
        )
    return out
