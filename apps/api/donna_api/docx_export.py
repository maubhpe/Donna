"""Local Word (.docx), review CSV, and review XLSX builders.

docx uses stdlib zip + OOXML only. XLSX uses openpyxl (API deps).
No conversion SaaS, no Graph.
"""

from __future__ import annotations

import csv
import io
import zipfile
from xml.sax.saxutils import escape

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CSV_MIME = "text/csv; charset=utf-8"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:styleId="Normal" w:default="1"><w:name w:val="Normal"/></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/></w:rPr></w:style>
</w:styles>
"""


def _t(text: str) -> str:
    return escape(text or "", {"'": "&apos;", '"': "&quot;"})


def _para(text: str, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    if not text:
        return f"<w:p>{ppr}</w:p>"
    runs = []
    for i, line in enumerate(text.split("\n")):
        if i:
            runs.append("<w:br/>")
        runs.append(f'<w:t xml:space="preserve">{_t(line)}</w:t>')
    return f"<w:p>{ppr}<w:r>{''.join(runs)}</w:r></w:p>"


def format_pin_line(pin: dict) -> str:
    loc = pin.get("locator") or ""
    loc_s = (" @ " + str(loc)) if loc else ""
    if pin.get("start") is not None and pin.get("end") is not None:
        span = " chars " + str(pin["start"]) + "-" + str(pin["end"])
    elif pin.get("ordinal") is not None:
        span = " chunk " + str(pin.get("ordinal"))
    else:
        span = ""
    quote = pin.get("snippet") or pin.get("quote") or pin.get("span") or ""
    quote_s = (' "' + str(quote) + '"') if quote else ""
    name = pin.get("filename") or "vault"
    return "[" + str(name) + loc_s + span + "]" + quote_s


def build_document_xml(*, title: str, body: str, pins: list[dict] | None = None) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">',
        "<w:body>",
        _para(title or "Donna deliverable", "Heading1"),
    ]
    for block in (body or "").split("\n\n"):
        parts.append(_para(block))
    pins = pins or []
    if pins:
        parts.append(_para("Citations (Donna vault)", "Heading2"))
        for pin in pins:
            parts.append(_para(format_pin_line(pin)))
    parts.append("<w:sectPr/>")
    parts.append("</w:body></w:document>")
    return "".join(parts)


def build_docx(*, title: str = "Donna deliverable", body: str = "", pins: list[dict] | None = None) -> bytes:
    """Return a .docx zip that contains [Content_Types].xml and word/document.xml."""
    document = build_document_xml(title=title, body=body, pins=pins)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CT)
        zf.writestr("_rels/.rels", _RELS)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS)
        zf.writestr("word/styles.xml", _STYLES)
        zf.writestr("word/document.xml", document)
    return buf.getvalue()


def docx_filename(name: str) -> str:
    raw = (name or "deliverable").replace("\\", "/").split("/")[-1].strip() or "deliverable"
    if "." in raw:
        stem = raw.rsplit(".", 1)[0] or "deliverable"
    else:
        stem = raw
    safe = "".join(c if c.isalnum() or c in "._- " else "_" for c in stem).strip() or "deliverable"
    return safe + ".docx"


def build_review_csv(schema: list[dict], rows: list[dict]) -> bytes:
    """UTF-8 CSV bytes. One grid row per row_index (or one row per cell if ungrouped)."""
    keys = [str(c.get("key") or "") for c in schema if str(c.get("key") or "")]
    labels = {
        str(c.get("key") or ""): str(c.get("label") or c.get("name") or c.get("key") or "")
        for c in schema
    }
    grouped: dict[int, dict] = {}
    sequential = 0
    for row in rows or []:
        if "row_index" in row and row.get("row_index") is not None:
            idx = int(row.get("row_index") or 0)
        else:
            idx = sequential
            sequential += 1
        bucket = grouped.setdefault(
            idx,
            {"locator": "", "file_id": "", "fields": {}},
        )
        if row.get("locator"):
            bucket["locator"] = str(row.get("locator") or "")
        if row.get("file_id"):
            bucket["file_id"] = str(row.get("file_id") or "")
        field_key = str(row.get("field_key") or "")
        if field_key:
            bucket["fields"][field_key] = str(row.get("field_value") or "")
        elif row.get("cells"):
            for cell in row.get("cells") or []:
                bucket["fields"][str(cell.get("column_key") or "")] = str(cell.get("value") or "")
        elif keys:
            # already a wide row
            for k in keys:
                if k in row:
                    bucket["fields"][k] = str(row.get(k) or "")
    header = ["row_index", "locator", "file_id"] + [labels.get(k, k) for k in keys]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    if grouped:
        for idx in sorted(grouped):
            bucket = grouped[idx]
            writer.writerow(
                [idx, bucket["locator"], bucket["file_id"]]
                + [bucket["fields"].get(k, "") for k in keys]
            )
    return buf.getvalue().encode("utf-8-sig")


def build_review_xlsx(schema: list[dict], rows: list[dict]) -> bytes:
    """XLSX bytes via openpyxl. One grid row per file (row_index) + schema columns."""
    from openpyxl import Workbook

    keys = [str(c.get("key") or "") for c in schema if str(c.get("key") or "")]
    labels = {
        str(c.get("key") or ""): str(c.get("label") or c.get("name") or c.get("key") or "")
        for c in schema
    }
    grouped: dict[int, dict] = {}
    sequential = 0
    for row in rows or []:
        if "row_index" in row and row.get("row_index") is not None:
            idx = int(row.get("row_index") or 0)
        else:
            idx = sequential
            sequential += 1
        bucket = grouped.setdefault(idx, {"locator": "", "file_id": "", "fields": {}})
        if row.get("locator"):
            bucket["locator"] = str(row.get("locator") or "")
        if row.get("file_id"):
            bucket["file_id"] = str(row.get("file_id") or "")
        field_key = str(row.get("field_key") or "")
        if field_key:
            bucket["fields"][field_key] = str(row.get("field_value") or "")
        elif row.get("cells"):
            for cell in row.get("cells") or []:
                bucket["fields"][str(cell.get("column_key") or "")] = str(cell.get("value") or "")
        elif keys:
            for k in keys:
                if k in row:
                    bucket["fields"][k] = str(row.get(k) or "")

    wb = Workbook()
    ws = wb.active
    ws.title = "Review"
    header = ["row_index", "locator", "file_id"] + [labels.get(k, k) for k in keys]
    ws.append(header)
    for idx in sorted(grouped):
        bucket = grouped[idx]
        ws.append(
            [idx, bucket["locator"], bucket["file_id"]]
            + [bucket["fields"].get(k, "") for k in keys]
        )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
