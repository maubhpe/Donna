"""Unused by hybrid retrieve. Vector is Qdrant only; this stub is not selected."""

from __future__ import annotations

from sqlalchemy import text

from donna_api.db import get_engine


class PgVectorDriver:
    name = "pgvector"

    def __init__(self, config: dict, collection: str):
        self.config = config
        self.collection = collection

    def ping(self) -> dict:
        try:
            engine = get_engine(self.config)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                try:
                    conn.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
                except Exception:
                    return {"ok": False, "error": "pgvector extension not available"}
            return {"ok": True, "driver": self.name, "collection": self.collection}
        except Exception as exc:
            return {"ok": False, "error": f"pgvector connectivity failed: {exc}"}

    def upsert(self, ids: list[str], vectors: list[list[float]], payloads: list[dict]) -> None:
        engine = get_engine(self.config)
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS donna_embeddings (
                      id TEXT PRIMARY KEY,
                      matter_id TEXT,
                      embedding TEXT,
                      payload TEXT
                    )
                    """
                )
            )
            for i, vec, payload in zip(ids, vectors, payloads, strict=True):
                conn.execute(
                    text(
                        """
                        INSERT INTO donna_embeddings (id, matter_id, embedding, payload)
                        VALUES (:id, :m, :e, :p)
                        ON CONFLICT (id) DO UPDATE SET embedding = :e, payload = :p
                        """
                    ),
                    {
                        "id": i,
                        "m": payload.get("matter_id", ""),
                        "e": ",".join(str(x) for x in vec),
                        "p": str(payload),
                    },
                )

    def search(self, vector: list[float], k: int, matter_id: str) -> list[dict]:
        # Stub ANN: return empty if no native vector column; FTS remains the P1 path.
        return []


    def ensure_collection(self, dim: int) -> None:
        return
