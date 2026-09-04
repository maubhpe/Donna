"""OOXML tracked-change redlines (w:del / w:ins). Stdlib zip + XML only.

Patterns inspired by sure-scale/doc-haus (MIT) redline ideas; Donna-native rewrite.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone

from donna_api.docx_export import _CT, _DOC_RELS, _RELS, _STYLES, _para, _t, build_docx

__all__ = [
    "RedlineEdit",
    "apply_redline_edits",
    "build_minimal_docx",
    "build_redline_docx",
    "has_tracked_changes",
    "list_tracked_change_tags",
]

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

_SETTINGS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:trackRevisions/>
</w:settings>
"""

_CT_REDLINE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
</Types>
"""

_DOC_RELS_REDLINE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
</Relationships>
"""


@dataclass
class RedlineEdit:
    find: str
    replace: str
    comment: str = ""
    author: str = "Donna"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _revision_markup(
    find: str,
    replace: str,
    *,
    rev_id: int,
    author: str,
    date: str,
) -> str:
    author_x = _t(author or "Donna")
    return (
        f'<w:del w:id="{rev_id}" w:author="{author_x}" w:date="{date}">'
        f'<w:r><w:delText xml:space="preserve">{_t(find)}</w:delText></w:r>'
        f"</w:del>"
        f'<w:ins w:id="{rev_id + 1}" w:author="{author_x}" w:date="{date}">'
        f'<w:r><w:t xml:space="preserve">{_t(replace)}</w:t></w:r>'
        f"</w:ins>"
    )


def _para_with_runs(inner: str, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}{inner}</w:p>"


def list_tracked_change_tags(docx_bytes: bytes) -> list[str]:
    """Return ordered unique tags among w:del / w:ins found in document.xml."""
    if not docx_bytes:
        return []
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    except Exception:
        return []
    tags: list[str] = []
    if "<w:del" in xml:
        tags.append("w:del")
    if "<w:ins" in xml:
        tags.append("w:ins")
    return tags


def has_tracked_changes(docx_bytes: bytes) -> bool:
    return bool(list_tracked_change_tags(docx_bytes))


def build_minimal_docx(*, title: str = "Document", body: str = "") -> bytes:
    """Plain .docx without revisions (source for apply_redline_edits)."""
    return build_docx(title=title, body=body, pins=[])


def _pack_docx(document_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CT_REDLINE)
        zf.writestr("_rels/.rels", _RELS)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS_REDLINE)
        zf.writestr("word/styles.xml", _STYLES)
        zf.writestr("word/settings.xml", _SETTINGS)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def build_redline_docx(
    *,
    title: str = "Donna redline",
    body: str = "",
    edits: list[RedlineEdit] | None = None,
) -> bytes:
    """Build a .docx applying find→replace as tracked changes in the body."""
    edits = [e for e in (edits or []) if (e.find or "").strip()]
    date = _now_iso()
    working = body or ""
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<w:document xmlns:w="{_W_NS}">',
        "<w:body>",
        _para(title or "Donna redline", "Heading1"),
    ]
    rev = 0
    landed: set[str] = set()
    cursor = working
    chunks: list[str] = []
    for ed in edits:
        find = ed.find
        if not find or find not in cursor:
            continue
        before, _, after = cursor.partition(find)
        if before:
            chunks.append(f'<w:r><w:t xml:space="preserve">{_t(before)}</w:t></w:r>')
        chunks.append(
            _revision_markup(
                find,
                ed.replace or "",
                rev_id=rev,
                author=ed.author or "Donna",
                date=date,
            )
        )
        landed.add(find)
        rev += 2
        cursor = after
    if chunks:
        if cursor:
            chunks.append(f'<w:r><w:t xml:space="preserve">{_t(cursor)}</w:t></w:r>')
        parts.append(_para_with_runs("".join(chunks)))
    elif working:
        for block in working.split("\n\n"):
            parts.append(_para(block))

    pending = [ed for ed in edits if ed.find not in landed]
    if pending:
        parts.append(_para("Proposed redlines", "Heading2"))
        for ed in pending:
            note = (
                f'<w:r><w:t xml:space="preserve">'
                f'{_t(((ed.comment or ed.find)[:200]) + ": ")}'
                f"</w:t></w:r>"
            )
            inner = _revision_markup(
                ed.find,
                ed.replace or "",
                rev_id=rev,
                author=ed.author or "Donna",
                date=date,
            )
            parts.append(_para_with_runs(note + inner))
            rev += 2

    parts.append("<w:sectPr/>")
    parts.append("</w:body></w:document>")
    return _pack_docx("".join(parts))


def _ensure_settings(parts: dict[str, bytes]) -> None:
    parts["word/settings.xml"] = _SETTINGS.encode("utf-8")
    rels_path = "word/_rels/document.xml.rels"
    rels = parts.get(rels_path, _DOC_RELS.encode("utf-8")).decode("utf-8", errors="replace")
    if "settings.xml" not in rels:
        insert = (
            '<Relationship Id="rId99" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" '
            'Target="settings.xml"/>'
        )
        if "</Relationships>" in rels:
            rels = rels.replace("</Relationships>", insert + "</Relationships>")
        else:
            rels = _DOC_RELS_REDLINE
        parts[rels_path] = rels.encode("utf-8")
    ct = parts.get("[Content_Types].xml", _CT.encode("utf-8")).decode("utf-8", errors="replace")
    if "word/settings.xml" not in ct:
        override = (
            '<Override PartName="/word/settings.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
        )
        if "</Types>" in ct:
            ct = ct.replace("</Types>", override + "</Types>")
        else:
            ct = _CT_REDLINE
        parts["[Content_Types].xml"] = ct.encode("utf-8")


def apply_redline_edits(source_docx: bytes, edits: list[RedlineEdit]) -> bytes:
    """Apply find→replace as w:del/w:ins on an existing .docx.

    Appends a Proposed redlines section with tracked changes (reliable across
    split w:t runs) so DoD tracked-change checks hold.
    """
    edits = [e for e in (edits or []) if (e.find or "").strip()]
    if not source_docx:
        return build_redline_docx(title="Donna redline", body="", edits=edits)
    try:
        with zipfile.ZipFile(io.BytesIO(source_docx), "r") as zf:
            parts = {name: zf.read(name) for name in zf.namelist()}
    except Exception:
        return build_redline_docx(title="Donna redline", body="", edits=edits)
    if "word/document.xml" not in parts:
        return build_redline_docx(title="Donna redline", body="", edits=edits)

    date = _now_iso()
    rev = 2000
    section = [_para("Donna proposed redlines", "Heading2")]
    for ed in edits:
        note = (
            f'<w:r><w:t xml:space="preserve">'
            f'{_t(((ed.comment or ed.find)[:200]) + ": ")}'
            f"</w:t></w:r>"
        )
        inner = _revision_markup(
            ed.find,
            ed.replace or "",
            rev_id=rev,
            author=ed.author or "Donna",
            date=date,
        )
        section.append(_para_with_runs(note + inner))
        rev += 2
    blob = "".join(section)
    xml = parts["word/document.xml"].decode("utf-8", errors="replace")
    if "</w:body>" in xml:
        xml = xml.replace("</w:body>", blob + "</w:body>")
    else:
        xml = xml + blob
    parts["word/document.xml"] = xml.encode("utf-8")
    _ensure_settings(parts)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    out = buf.getvalue()
    if edits and not has_tracked_changes(out):
        return build_redline_docx(
            title="Donna redline",
            body="\n\n".join(ed.find for ed in edits),
            edits=edits,
        )
    return out
