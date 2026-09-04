"""OOXML tracked-change redlines and counsel memos. No model host."""

from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NSMAP = {"w": W_NS}

FIXTURE_NDA = (
    "This NDA is governed by the laws of California. "
    "The receiving party accepts unlimited liability for any breach. "
    "Confidentiality survives termination."
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_memo_bytes(*, title: str, positions: list[str]) -> bytes:
    doc = Document()
    doc.add_heading(title or "Counsel memo", level=0)
    doc.add_paragraph("Donna playbook memo. Not legal advice. Local-only.")
    for line in positions:
        doc.add_paragraph(line, style="List Bullet")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_source_docx_bytes(text: str) -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _patch_document_xml(xml: bytes, find: str, replace: str, *, author: str = "Donna") -> bytes:
    root = etree.fromstring(xml)
    for node in root.xpath(".//w:t", namespaces=NSMAP):
        raw = node.text or ""
        if find not in raw:
            continue
        parent_r = node.getparent()
        parent_p = parent_r.getparent() if parent_r is not None else None
        if parent_p is None:
            continue
        before, after = raw.split(find, 1)
        node.text = before
        rev = str(abs(hash(find)) % 100000)
        when = _now_iso()
        delete = etree.Element(qn("w:del"))
        delete.set(qn("w:id"), rev)
        delete.set(qn("w:author"), author)
        delete.set(qn("w:date"), when)
        del_r = etree.SubElement(delete, qn("w:r"))
        del_t = etree.SubElement(del_r, qn("w:delText"))
        del_t.text = find
        insert = etree.Element(qn("w:ins"))
        insert.set(qn("w:id"), str(int(rev) + 1))
        insert.set(qn("w:author"), author)
        insert.set(qn("w:date"), when)
        ins_r = etree.SubElement(insert, qn("w:r"))
        ins_t = etree.SubElement(ins_r, qn("w:t"))
        ins_t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        ins_t.text = replace
        idx = list(parent_p).index(parent_r) + 1
        parent_p.insert(idx, delete)
        parent_p.insert(idx + 1, insert)
        if after:
            tail_r = etree.Element(qn("w:r"))
            tail_t = etree.SubElement(tail_r, qn("w:t"))
            tail_t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            tail_t.text = after
            parent_p.insert(idx + 2, tail_r)
        break
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def build_redline_bytes(
    source_text: str,
    *,
    find: str = "unlimited liability",
    replace: str = "liability capped at 12 months of fees",
    author: str = "Donna",
) -> bytes:
    source = build_source_docx_bytes(source_text)
    buf = BytesIO()
    with zipfile.ZipFile(BytesIO(source), "r") as zin, zipfile.ZipFile(
        buf, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = _patch_document_xml(data, find, replace, author=author)
            zout.writestr(item, data)
    return buf.getvalue()


def document_has_revisions(data: bytes) -> bool:
    with zipfile.ZipFile(BytesIO(data)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    return "<w:ins" in xml and "<w:del" in xml


def write_pair(directory: str | Path, *, source_text: str = FIXTURE_NDA) -> tuple[Path, Path]:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    memo = folder / "memo.docx"
    redline = folder / "redline.docx"
    memo.write_bytes(
        build_memo_bytes(
            title="NDA counsel memo",
            positions=[
                "Firm position: cap liability at 12 months of fees.",
                "Redline replaces 'unlimited liability' with a 12-month fee cap.",
            ],
        )
    )
    redline.write_bytes(build_redline_bytes(source_text))
    return memo, redline
