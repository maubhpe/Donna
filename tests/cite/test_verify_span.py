"""Phase 2: verify_span planted quote hits; mutated quote misses."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "packages" / "shared-py"))

from donna_api.review_tables import verify_span  # noqa: E402


SOURCE = (
    "This Non-Disclosure Agreement is governed by the laws of New South Wales. "
    "The Term of this Agreement is three (3) years from the Effective Date."
)


def test_planted_quote_hits() -> None:
    quote = "governed by the laws of New South Wales"
    span = verify_span(SOURCE, quote)
    assert span is not None
    start, end = span
    assert SOURCE[start:end] == quote


def test_mutated_quote_misses() -> None:
    assert verify_span(SOURCE, "governed by the laws of Victoria") is None
    assert verify_span(SOURCE, "governed by the laws of New  South Wales") is None  # extra space
    assert verify_span(SOURCE, "") is None
    assert verify_span("", "anything") is None
