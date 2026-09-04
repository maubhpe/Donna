"""Opt-in workforce: parallel retrieve+review, then challenger, then merge."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from donna_harness.challenger import challenge_claims


def _event(worker_id: str, worker_type: str, tool: str, status: str) -> dict[str, str]:
    return {
        "worker_id": worker_id,
        "worker_type": worker_type,
        "tool": tool,
        "status": status,
    }


def _default_retrieve(query: str, source_text: str) -> dict[str, Any]:
    _ = query
    snippet = (source_text or "")[:240]
    return {"quotes": [snippet] if snippet else [], "tool": "vault_search"}


def _default_review(query: str, quotes: list[str]) -> list[dict[str, Any]]:
    _ = query
    claims = []
    for i, q in enumerate(quotes or []):
        claims.append({"id": f"review-{i + 1}", "text": q[:200], "quote": q})
    return claims


def run_workforce(
    *,
    query: str,
    source_text: str,
    extra_claims: list[dict[str, Any]] | None = None,
    retrieve_fn: Callable[[str, str], dict[str, Any]] | None = None,
    review_fn: Callable[[str, list[str]], list[dict[str, Any]]] | None = None,
    parallel: bool = True,
) -> dict[str, Any]:
    """Run retrieve and review (optionally in parallel), then challenge, then merge.

    No model host. Events are worker_id / tool / status only.
    """
    retrieve = retrieve_fn or _default_retrieve
    review = review_fn or _default_review
    events: list[dict[str, Any]] = [
        _event("counsel", "chief_of_staff", "plan", "started"),
    ]

    def do_retrieve() -> dict[str, Any]:
        events.append(_event("retriever", "retriever", "vault_search", "running"))
        out = retrieve(query, source_text)
        events.append(_event("retriever", "retriever", "vault_search", "completed"))
        return out

    def do_review(quotes: list[str] | None = None) -> list[dict[str, Any]]:
        events.append(_event("reviewer", "reviewer", "extract_field", "running"))
        out = review(query, quotes or [])
        events.append(_event("reviewer", "reviewer", "extract_field", "completed"))
        return out

    retrieved: dict[str, Any] = {}
    reviewed: list[dict[str, Any]] = []
    if parallel:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_r = pool.submit(do_retrieve)
            fut_v = pool.submit(do_review, [])
            retrieved = fut_r.result()
            reviewed = fut_v.result()
        quotes = list(retrieved.get("quotes") or [])
        if quotes and not reviewed:
            reviewed = review(query, quotes)
    else:
        retrieved = do_retrieve()
        reviewed = do_review(list(retrieved.get("quotes") or []))

    claims = list(reviewed or []) + list(extra_claims or [])
    challenged = challenge_claims(claims, source_text)
    events.extend(challenged.get("events") or [])
    events.append(_event("counsel", "chief_of_staff", "merge", "completed"))
    return {
        "retrieved": {"quote_count": len(retrieved.get("quotes") or [])},
        "survivors": challenged["survivors"],
        "dropped": challenged["dropped"],
        "merge": challenged["merge"],
        "events": events,
        "parallel": bool(parallel),
    }
