"""Hybrid retrieval used by chat, specialists, and review cells.

FTS over local vault text (Postgres tsvector + pg_trgm when available; sqlite
token match for tests). Vector search is Qdrant only, through the same
assert_allowed + httpx gate the API uses for other outbound calls. Embeddings
come from the configured private inference endpoint (inference.base_url plus
embed_model) which must be allowlisted and non-empty. Empty vector URL, empty
inference.base_url, or empty embed_model skips vector and returns FTS-only
results. Donna does not call a public embed API, does not invent a Qdrant host,
and does not use pgvector.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from donna_api.models import Chunk, File, VectorStoreConfig
from donna_api.citations import enrich_hits
from donna_api.retrieval import fts_search, get_vector_driver, rrf_merge
from donna_api.runtime import vector_url
from donna_shared.egress import EgressDenied
from donna_shared.inference import InferenceNotConfigured


def resolve_vector_url(row: VectorStoreConfig | None, config: dict) -> str:
    if row is not None and str(row.url or "").strip():
        return str(row.url).strip().rstrip("/")
    return str(vector_url(config) or "").strip().rstrip("/")


def _embed_cfg(config: dict) -> tuple[str, str, str]:
    inf = config.get("inference") or {}
    return (
        str(inf.get("base_url") or "").strip(),
        str(inf.get("embed_model") or "").strip(),
        str(inf.get("api_key") or ""),
    )


def _active_vector_row(db: Session) -> VectorStoreConfig | None:
    return db.query(VectorStoreConfig).filter(VectorStoreConfig.is_active.is_(True)).first()


def maybe_index_vectors(
    db: Session,
    config: dict,
    chunks: list[Chunk],
    filename: str = "",
) -> None:
    """Best-effort Qdrant upsert. Never blocks ingest; never phones a public host."""
    if not chunks:
        return
    row = _active_vector_row(db)
    url = resolve_vector_url(row, config)
    embed_url, embed_model, api_key = _embed_cfg(config)
    if not url or not embed_url or not embed_model:
        return
    try:
        from donna_api.llm import embed_texts

        texts = [c.text or "" for c in chunks]
        vectors = embed_texts(config, embed_url, api_key, embed_model, texts)
        if not vectors or len(vectors) != len(chunks):
            return
        driver = get_vector_driver(row, config)
        dim = len(vectors[0]) if vectors[0] else 0
        if dim:
            driver.ensure_collection(dim)
        ids = [c.id for c in chunks]
        payloads = []
        for c in chunks:
            f = db.get(File, c.file_id)
            payloads.append(
                {
                    "chunk_id": c.id,
                    "file_id": c.file_id,
                    "filename": filename or (f.filename if f else ""),
                    "locator": c.locator,
                    "ordinal": c.ordinal,
                    "text": (c.text or "")[:400],
                    "matter_id": c.matter_id,
                    "char_start": getattr(c, "char_start", None),
                    "char_end": getattr(c, "char_end", None),
                }
            )
        driver.upsert(ids, vectors, payloads)
    except (InferenceNotConfigured, EgressDenied, Exception):
        return


def hybrid_retrieve(db: Session, config: dict, matter_id: str, query: str, k: int = 8) -> list[dict]:
    fts_hits = fts_search(db, matter_id, query, limit=k)
    embed_url, embed_model, api_key = _embed_cfg(config)
    row = _active_vector_row(db)
    url = resolve_vector_url(row, config)
    if not url or not embed_url or not embed_model:
        return enrich_hits(db, fts_hits, matter_id)
    vec_hits: list[dict] = []
    try:
        from donna_api.llm import embed_texts

        driver = get_vector_driver(row, config)
        vectors = embed_texts(config, embed_url, api_key, embed_model, [query])
        if vectors:
            vec_hits = driver.search(vectors[0], k, matter_id)
    except (InferenceNotConfigured, EgressDenied, Exception):
        vec_hits = []
    if vec_hits:
        return enrich_hits(db, rrf_merge(fts_hits, vec_hits, k=k), matter_id)
    return enrich_hits(db, fts_hits, matter_id)
