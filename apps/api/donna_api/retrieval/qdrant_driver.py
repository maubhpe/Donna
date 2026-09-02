from __future__ import annotations

import httpx

from donna_shared.egress import EgressDenied, assert_allowed


class QdrantDriver:
    """Allowlisted Qdrant HTTP. Empty URL is fail-closed (no request, no public host)."""

    name = "qdrant"

    def __init__(self, config: dict, url: str, collection: str, api_key: str = ""):
        self.config = config
        self.url = (url or "").rstrip("/")
        self.collection = collection or "donna_chunks"
        self.api_key = api_key or ""

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["api-key"] = self.api_key
        return headers

    def _request(self, method: str, path: str, *, timeout: float, json: dict | None = None):
        if not self.url:
            raise RuntimeError("vector url is empty")
        assert_allowed(self.url, self.config)
        target = f"{self.url}{path}"
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            r = client.request(method, target, headers=self._headers(), json=json)
            if r.status_code in (301, 302, 303, 307, 308):
                loc = (r.headers.get("location") or "").strip()
                if loc:
                    try:
                        assert_allowed(str(r.url.join(loc)), self.config)
                    except EgressDenied as exc:
                        raise EgressDenied("qdrant redirect denied") from exc
                raise EgressDenied("qdrant redirect denied")
            return r

    def ping(self) -> dict:
        if not self.url:
            return {"ok": False, "error": "vector url is empty"}
        try:
            r = self._request("GET", "/readyz", timeout=5.0)
            if r.status_code >= 400:
                r = self._request("GET", "/collections", timeout=5.0)
            r.raise_for_status()
            return {"ok": True, "driver": self.name, "url": self.url, "collection": self.collection}
        except EgressDenied as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"qdrant connectivity failed: {exc}"}

    def ensure_collection(self, dim: int) -> None:
        if not self.url or not dim:
            return
        r = self._request("GET", f"/collections/{self.collection}", timeout=10.0)
        if r.status_code == 200:
            return
        distance = str(((self.config.get("vector") or {}).get("distance") or "cosine")).capitalize()
        if distance.lower() == "cosine":
            distance = "Cosine"
        r = self._request(
            "PUT",
            f"/collections/{self.collection}",
            timeout=15.0,
            json={"vectors": {"size": int(dim), "distance": distance}},
        )
        r.raise_for_status()

    def upsert(self, ids: list[str], vectors: list[list[float]], payloads: list[dict]) -> None:
        if not self.url:
            raise RuntimeError("vector url is empty")
        points = [
            {"id": i, "vector": v, "payload": p}
            for i, v, p in zip(ids, vectors, payloads, strict=True)
        ]
        r = self._request(
            "PUT",
            f"/collections/{self.collection}/points?wait=true",
            timeout=30.0,
            json={"points": points},
        )
        r.raise_for_status()

    def search(self, vector: list[float], k: int, matter_id: str) -> list[dict]:
        if not self.url:
            return []
        body = {
            "vector": vector,
            "limit": k,
            "with_payload": True,
            "filter": {"must": [{"key": "matter_id", "match": {"value": matter_id}}]},
        }
        r = self._request(
            "POST",
            f"/collections/{self.collection}/points/search",
            timeout=15.0,
            json=body,
        )
        r.raise_for_status()
        hits = r.json().get("result") or []
        out = []
        for h in hits:
            payload = h.get("payload") or {}
            out.append(
                {
                    "chunk_id": payload.get("chunk_id") or str(h.get("id")),
                    "file_id": payload.get("file_id", ""),
                    "filename": payload.get("filename", ""),
                    "locator": payload.get("locator", ""),
                    "ordinal": payload.get("ordinal", 0),
                    "quote": (payload.get("text") or "")[:400],
                    "snippet": (payload.get("text") or "")[:400],
                    "start": payload.get("char_start", payload.get("start")),
                    "end": payload.get("char_end", payload.get("end")),
                    "score": float(h.get("score") or 0),
                    "source": "vector",
                }
            )
        return out
