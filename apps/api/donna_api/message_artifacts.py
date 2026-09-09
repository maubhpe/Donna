"""Embed / parse Office download chips on assistant messages (no schema migration).

Trailer form (stripped from lawyer-facing markdown):
  <!--donna-artifacts:[{...}]-->
Each artifact: id, filename, mime, download_url, byte_size (optional).
"""

from __future__ import annotations

import json
import re
from typing import Any

_TRAILER_RE = re.compile(
    r"\n*<!--\s*donna-artifacts\s*:\s*(\[.*?\])\s*-->\s*\Z",
    re.DOTALL,
)

_MD_DOWNLOAD_RE = re.compile(
    r"\[([^\]]+)\]\((/v1/outputs/[0-9a-fA-F-]{36}/(?:download|docx))\)",
)


def encode_artifacts_trailer(artifacts: list[dict[str, Any]] | None) -> str:
    clean: list[dict[str, Any]] = []
    for art in artifacts or []:
        if not isinstance(art, dict):
            continue
        aid = str(art.get("id") or art.get("output_id") or "").strip()
        filename = str(art.get("filename") or "").strip()
        if not aid and not filename:
            continue
        download = str(art.get("download_url") or art.get("url") or "").strip()
        if not download and aid:
            download = f"/v1/outputs/{aid}/download"
        clean.append(
            {
                "id": aid,
                "filename": filename or "deliverable.docx",
                "mime": str(art.get("mime") or ""),
                "download_url": download,
                "byte_size": int(art.get("byte_size") or 0),
            }
        )
    if not clean:
        return ""
    return "\n\n<!--donna-artifacts:" + json.dumps(clean, separators=(",", ":")) + "-->"


def split_artifacts(content: str) -> tuple[str, list[dict[str, Any]]]:
    """Return (display_text, artifacts). Trailer stripped from display_text."""
    text = content or ""
    arts: list[dict[str, Any]] = []
    m = _TRAILER_RE.search(text)
    if m:
        try:
            raw = json.loads(m.group(1))
            if isinstance(raw, list):
                arts = [a for a in raw if isinstance(a, dict)]
        except json.JSONDecodeError:
            arts = []
        text = text[: m.start()].rstrip()
    if not arts:
        # Fallback: markdown download links left in prose.
        for match in _MD_DOWNLOAD_RE.finditer(content or ""):
            arts.append(
                {
                    "id": "",
                    "filename": match.group(1).strip() or "download",
                    "mime": "",
                    "download_url": match.group(2),
                    "byte_size": 0,
                }
            )
    return text, arts


def attach_artifacts(content: str, artifacts: list[dict[str, Any]] | None) -> str:
    body, existing = split_artifacts(content or "")
    merged = list(existing)
    seen = {(a.get("id"), a.get("download_url"), a.get("filename")) for a in merged}
    for art in artifacts or []:
        if not isinstance(art, dict):
            continue
        key = (art.get("id"), art.get("download_url"), art.get("filename"))
        if key in seen:
            continue
        merged.append(art)
        seen.add(key)
    trailer = encode_artifacts_trailer(merged)
    return (body.rstrip() + trailer) if trailer else body


def artifact_payload(art: dict[str, Any]) -> dict[str, Any]:
    aid = str(art.get("id") or art.get("output_id") or "").strip()
    download = str(art.get("download_url") or art.get("url") or "").strip()
    if not download and aid:
        download = f"/v1/outputs/{aid}/download"
    return {
        "id": aid,
        "filename": str(art.get("filename") or "deliverable.docx"),
        "mime": str(art.get("mime") or ""),
        "download_url": download,
        "byte_size": int(art.get("byte_size") or 0),
    }
