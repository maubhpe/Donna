"""Deterministic field extract + citation verify. No model host."""

from __future__ import annotations

import re
from typing import Any

NOT_FOUND = "not found"

_STOP = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "what",
    "which",
    "who",
    "whom",
    "whose",
    "where",
    "when",
    "why",
    "how",
    "do",
    "does",
    "did",
    "of",
    "for",
    "to",
    "in",
    "on",
    "at",
    "by",
    "from",
    "with",
    "and",
    "or",
    "as",
    "this",
    "that",
    "these",
    "those",
    "it",
    "its",
}

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[a-z0-9$%]+")


def normalize_ws(text: str) -> str:
    return " ".join((text or "").split())


def verify_span(source: str, quote: str) -> bool:
    """True only if the quoted text exists in the source (normalized whitespace)."""
    q = normalize_ws(quote)
    if not q:
        return False
    return q in normalize_ws(source)


def _keywords(question: str) -> list[str]:
    words = _WORD.findall((question or "").lower())
    return [w for w in words if w not in _STOP and len(w) > 1]


def _sentences(text: str) -> list[str]:
    body = normalize_ws(text)
    if not body:
        return []
    parts = [p.strip() for p in _SENT_SPLIT.split(body) if p.strip()]
    return parts or [body]


def extract_field(text: str, question: str) -> dict[str, Any]:
    """Pull an answer span from local text. Fail closed to not found. No LLM."""
    source = text or ""
    keys = _keywords(question)
    best = ""
    best_score = 0
    for sent in _sentences(source):
        low = sent.lower()
        score = sum(1 for k in keys if k in low)
        if score > best_score:
            best_score = score
            best = sent
    if best_score <= 0 or not best:
        return {
            "answer": NOT_FOUND,
            "quote": "",
            "start": None,
            "end": None,
            "verified": False,
        }
    raw = source
    start = raw.find(best)
    if start < 0:
        collapsed = normalize_ws(raw)
        start = collapsed.find(normalize_ws(best))
        if start < 0:
            start = None
            end = None
        else:
            end = start + len(normalize_ws(best))
    else:
        end = start + len(best)
    verified = verify_span(source, best)
    if not verified:
        return {
            "answer": NOT_FOUND,
            "quote": "",
            "start": None,
            "end": None,
            "verified": False,
        }
    return {
        "answer": best,
        "quote": best,
        "start": start,
        "end": end,
        "verified": True,
    }


def pin_from_extract(
    *,
    file_id: str | None,
    locator: str,
    extracted: dict[str, Any],
    filename: str = "",
    chunk_id: str | None = None,
    ordinal: int = 0,
) -> dict[str, Any]:
    quote = str(extracted.get("quote") or "")
    return {
        "file_id": file_id,
        "locator": locator or "",
        "quote": quote,
        "snippet": quote,
        "char_span": [extracted.get("start"), extracted.get("end")],
        "start": extracted.get("start"),
        "end": extracted.get("end"),
        "filename": filename,
        "chunk_id": chunk_id,
        "ordinal": ordinal,
        "href": f"/v1/files/{file_id}/span" if file_id else "",
    }
