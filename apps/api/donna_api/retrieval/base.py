from __future__ import annotations

from typing import Protocol

from donna_api.models import VectorStoreConfig
from donna_api.security import decrypt_secret


class VectorDriver(Protocol):
    name: str

    def ping(self) -> dict: ...
    def upsert(self, ids: list[str], vectors: list[list[float]], payloads: list[dict]) -> None: ...
    def search(self, vector: list[float], k: int, matter_id: str) -> list[dict]: ...
    def ensure_collection(self, dim: int) -> None: ...


def get_vector_driver(row: VectorStoreConfig | None, config: dict) -> VectorDriver:
    """Qdrant is the only vector store. pgvector is never selected."""
    from donna_api.retrieval.qdrant_driver import QdrantDriver
    from donna_api.runtime import vector_url

    url = (row.url if row and row.url else vector_url(config)) or ""
    collection = row.collection if row else ((config.get("vector") or {}).get("collection") or "donna_chunks")
    api_key = decrypt_secret(row.api_key_enc, config) if row else ((config.get("vector") or {}).get("api_key") or "")
    return QdrantDriver(
        config=config,
        url=url,
        collection=collection or "donna_chunks",
        api_key=api_key or "",
    )
