"""Assumption challenger. Drops claims whose quote is not in the source."""

from __future__ import annotations

from typing import Any


def normalize_ws(text: str) -> str:
    return " ".join((text or "").split())


def quote_in_source(quote: str, source: str) -> bool:
    q = normalize_ws(quote)
    if not q:
        return False
    body = normalize_ws(source)
    return q in body or q.casefold() in body.casefold()


def challenge_claims(
    claims: list[dict[str, Any]],
    source_text: str,
) -> dict[str, Any]:
    """Keep only claims with a verifiable quote in source_text.

    Does not call a model. Live Ollama challenger quality = Test Pending.
    Events never include prompts or full vault bytes.
    """
    survivors: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for i, raw in enumerate(claims or []):
        claim = dict(raw or {})
        cid = str(claim.get("id") or f"claim-{i + 1}")
        quote = str(claim.get("quote") or claim.get("evidence") or "")
        text = str(claim.get("text") or claim.get("claim") or quote)
        ok = quote_in_source(quote, source_text)
        item = {
            "id": cid,
            "text": text[:400],
            "quote": quote[:400],
            "status": "survived" if ok else "dropped",
        }
        events.append(
            {
                "worker_id": "challenger",
                "worker_type": "challenger",
                "tool": "verify_span",
                "status": "completed" if ok else "dropped",
                "claim_id": cid,
            }
        )
        if ok:
            survivors.append(item)
        else:
            item["reason"] = "quote not in source"
            dropped.append(item)
    merge = {
        "accepted": [c["text"] for c in survivors],
        "rejected": [c["id"] for c in dropped],
    }
    return {
        "survivors": survivors,
        "dropped": dropped,
        "merge": merge,
        "events": events,
    }
