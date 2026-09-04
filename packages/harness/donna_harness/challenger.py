"""Challenger: attack draft claims; demand citations; strip or flag unverified sentences.

Deterministic, no GPU required. A sentence is verified when it contains a [n]
citation marker OR is purely structural (headings, bullets without claims).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Sentence split that keeps trailing punctuation.
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_CITE = re.compile(r"\[\d+\]")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s")
_STRUCTURAL = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:#{1,6}\s*)?(?:outcome|plan|draft|deliverable|memo|notes?)\s*:?\s*$",
    re.I,
)


@dataclass
class ChallengeResult:
    original: str
    cleaned: str
    flagged: list[str] = field(default_factory=list)
    stripped: list[str] = field(default_factory=list)
    verified_count: int = 0
    unverified_count: int = 0

    def to_dict(self) -> dict:
        return {
            "original": self.original,
            "cleaned": self.cleaned,
            "flagged": list(self.flagged),
            "stripped": list(self.stripped),
            "verified_count": self.verified_count,
            "unverified_count": self.unverified_count,
        }


def _is_structural(sentence: str) -> bool:
    s = (sentence or "").strip()
    if not s:
        return True
    if _HEADING.match(s):
        return True
    if _STRUCTURAL.match(s):
        return True
    # Very short labels / section markers without a verb claim
    if len(s) < 4:
        return True
    return False


def challenge_draft(text: str, *, mode: str = "flag") -> ChallengeResult:
    """Challenge a draft. mode: 'flag' (default) or 'strip'.

    - flag: keep sentence but wrap with «UNVERIFIED: …»
    - strip: drop unverified claim sentences from cleaned output
    """
    raw = text or ""
    parts = [p for p in _SENT_SPLIT.split(raw) if p is not None]
    # Re-split more carefully when no punctuation
    if len(parts) <= 1 and "\n" in raw:
        parts = [p for p in raw.splitlines() if p.strip()]
    cleaned_parts: list[str] = []
    flagged: list[str] = []
    stripped: list[str] = []
    verified = 0
    unverified = 0
    action = (mode or "flag").strip().lower()
    if action not in {"flag", "strip"}:
        action = "flag"

    for part in parts:
        sentence = part.strip()
        if not sentence:
            continue
        if _is_structural(sentence):
            cleaned_parts.append(sentence)
            continue
        if _CITE.search(sentence):
            verified += 1
            cleaned_parts.append(sentence)
            continue
        unverified += 1
        if action == "strip":
            stripped.append(sentence)
            continue
        marked = f"«UNVERIFIED: {sentence}»"
        flagged.append(sentence)
        cleaned_parts.append(marked)

    # Preserve paragraph-ish joining
    cleaned = "\n\n".join(cleaned_parts) if "\n" in raw else " ".join(cleaned_parts)
    if "\n" in raw and len(parts) > 1:
        # Prefer line join when original was multiline
        cleaned = "\n".join(cleaned_parts)
    return ChallengeResult(
        original=raw,
        cleaned=cleaned.strip(),
        flagged=flagged,
        stripped=stripped,
        verified_count=verified,
        unverified_count=unverified,
    )
