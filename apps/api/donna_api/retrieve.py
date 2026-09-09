"""Hybrid retrieval used by chat, specialists, and review cells.

FTS over local vault text (Postgres tsvector + pg_trgm when available; sqlite
token match for tests). Vector search is Qdrant only, through the same
assert_allowed + httpx gate the API uses for other outbound calls. Embeddings
come from the configured private inference endpoint (inference.base_url plus
embed_model) which must be allowlisted and non-empty. Empty vector URL, empty
inference.base_url, or empty embed_model skips vector and returns FTS-only
results. Donna does not call a public embed API, does not invent a Qdrant host,
and does not use pgvector.

L4/F3: optional Library shelf retrieval is gated by library_retrieval / library_on.
When off, only matter vault hits are returned. When on, approved org Library
items (title/summary/body_text) are merged with matter hits. An optional
library_key(s) / library_id(s) filter to the selected Library/Libraries (F3/U1). Chat history
is supplied by the chat/tool loop separately — not by this module.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from donna_api.memory import library_retrievable
from donna_api.models import Chunk, File, LibraryItem, VectorStoreConfig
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


def library_retrieve(
    db: Session,
    org_id: str,
    query: str,
    *,
    library_on: bool,
    k: int = 8,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> list[dict]:
    """Opt-in firm Library shelf search (L4/F3/U1). No-op when library_on is false.

    Keyword match over approved LibraryItem title/summary/body_text for the org.
    When library_key(s) / library_id(s) are set, only those selected Libraries are searched.
    Does not touch Matter vault chunks or object-store bytes.
    """
    if not library_on:
        return []
    q = (query or "").strip()
    if not q or not (org_id or "").strip():
        return []
    tokens = [t for t in re.split(r"\W+", q.lower()) if t]
    if not tokens:
        return []
    from donna_api.library_context import library_items_for_run

    pairs = library_items_for_run(
        db,
        org_id,
        library_on=True,
        library_key=library_key,
        library_id=library_id,
        library_keys=library_keys,
        library_ids=library_ids,
    )
    scored: list[tuple[float, LibraryItem]] = []
    for item, _coll in pairs:
        if not library_retrievable(item, library_on=True):
            continue
        hay = f"{item.title or ''} {item.summary or ''} {item.body_text or ''}".lower()
        score = sum(1.0 for t in tokens if t in hay)
        if score:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    out: list[dict] = []
    for score, item in scored[: max(1, int(k or 8))]:
        snippet = (item.body_text or item.summary or item.title or "")[:400]
        fname = (item.filename or "").strip() or (item.title or "library-item")
        out.append(
            {
                "chunk_id": None,
                "file_id": None,
                "library_item_id": item.id,
                "filename": fname,
                "locator": f"library:{item.id}",
                "ordinal": 0,
                "quote": snippet,
                "snippet": snippet,
                "start": None,
                "end": None,
                "score": float(score),
                "source": "library",
            }
        )
    return out


def _matter_hybrid(db: Session, config: dict, matter_id: str, query: str, k: int) -> list[dict]:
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


def hybrid_retrieve(
    db: Session,
    config: dict,
    matter_id: str,
    query: str,
    k: int = 8,
    *,
    org_id: str = "",
    library_retrieval: bool = False,
    library_on: bool | None = None,
    library_key: str = "",
    library_id: str = "",
    library_keys: list[str] | None = None,
    library_ids: list[str] | None = None,
) -> list[dict]:
    """Matter vault hybrid retrieve; optionally merge Library shelf when opted in (L4/F3/U1).

    library_retrieval / library_on default false — Library is never queried unless
    the Legal Assistant Library control (or library_key(s) selection) is on.
    library_key(s) / library_id(s) narrow enrichment to those selected Libraries.
    """
    from donna_api.library_context import library_opt_in

    use_library = library_opt_in(
        library_retrieval=bool(library_retrieval if library_on is None else library_on),
        library_key=library_key,
        library_id=library_id,
        library_keys=library_keys,
        library_ids=library_ids,
    )
    matter_hits = _matter_hybrid(db, config, matter_id, query, k)
    if not use_library:
        return matter_hits
    lib_hits = library_retrieve(
        db,
        org_id or "",
        query,
        library_on=True,
        k=k,
        library_key=library_key,
        library_id=library_id,
        library_keys=library_keys,
        library_ids=library_ids,
    )
    if not lib_hits:
        return matter_hits
    # Matter + Library: keep both sources, prefer higher score, cap at 2k.
    combined = list(matter_hits) + list(lib_hits)
    combined.sort(key=lambda h: float(h.get("score") or 0), reverse=True)
    return combined[: max(int(k or 8) * 2, int(k or 8))]
