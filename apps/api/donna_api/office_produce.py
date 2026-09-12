"""Local Office produce (DOCX / XLSX / PPTX / CSV). MIT stack only — no Graph, no SaaS.

Uses python-docx, openpyxl, and python-pptx (already in requirements.txt).
Rejects docxtpl (LGPL). Simple {{key}} / {key} placeholder fill for Library
Form-Templates — no docxtemplater dependency required.
Filled templates and new files are Matter Outputs only — never mutate Library bytes.
"""

from __future__ import annotations

import io
import re
from typing import Any

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
CSV_MIME = "text/csv; charset=utf-8"

OFFICE_MIMES = {
    "docx": DOCX_MIME,
    "xlsx": XLSX_MIME,
    "pptx": PPTX_MIME,
    "csv": CSV_MIME,
}

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}|\{([A-Za-z0-9_.-]+)\}")


def normalize_kind(kind: str | None, filename: str = "", mime: str = "") -> str:
    raw = (kind or "").strip().lower().lstrip(".")
    if raw in OFFICE_MIMES:
        return raw
    name = (filename or "").strip().lower()
    for ext in OFFICE_MIMES:
        if name.endswith("." + ext):
            return ext
    mime_l = (mime or "").strip().lower()
    for ext, m in OFFICE_MIMES.items():
        if mime_l == m or mime_l.endswith(ext):
            return ext
    return ""


def office_filename(name: str, kind: str) -> str:
    ext = normalize_kind(kind) or "docx"
    raw = (name or "deliverable").replace("\\", "/").split("/")[-1].strip() or "deliverable"
    if "." in raw:
        stem = raw.rsplit(".", 1)[0] or "deliverable"
    else:
        stem = raw
    safe = "".join(c if c.isalnum() or c in "._- " else "_" for c in stem).strip() or "deliverable"
    return f"{safe}.{ext}"


def mime_for(kind: str) -> str:
    return OFFICE_MIMES.get(normalize_kind(kind) or "docx", DOCX_MIME)


def _paragraphs_from_body(body: str) -> list[str]:
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    blocks = [b.strip() for b in text.split("\n\n")]
    return [b for b in blocks if b] or [text]


def produce_docx(*, title: str = "Donna deliverable", body: str = "", pins: list[dict] | None = None) -> bytes:
    """Build a .docx from title + body (+ optional citation pins)."""
    from docx import Document

    doc = Document()
    heading = (title or "Donna deliverable").strip() or "Donna deliverable"
    doc.add_heading(heading, level=1)
    for block in _paragraphs_from_body(body):
        for line in block.split("\n"):
            doc.add_paragraph(line)
    pins = pins or []
    if pins:
        doc.add_heading("Citations (Donna vault)", level=2)
        for pin in pins:
            if not isinstance(pin, dict):
                continue
            try:
                from donna_api.docx_export import format_pin_line

                doc.add_paragraph(format_pin_line(pin))
            except Exception:
                name = pin.get("filename") or "vault"
                quote = pin.get("snippet") or pin.get("quote") or ""
                doc.add_paragraph(f"[{name}] {quote}".strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def produce_xlsx(
    *,
    title: str = "Donna sheet",
    body: str = "",
    rows: list[list[Any]] | None = None,
    headers: list[str] | None = None,
) -> bytes:
    """Build a simple .xlsx workbook. rows are lists of cell values; body becomes a Notes sheet."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    sheet_title = (title or "Donna").strip()[:31] or "Donna"
    ws.title = sheet_title
    if headers:
        ws.append([str(h) for h in headers])
    if rows:
        for row in rows:
            if isinstance(row, dict):
                if headers:
                    ws.append([row.get(h, "") for h in headers])
                else:
                    ws.append([str(v) for v in row.values()])
            elif isinstance(row, (list, tuple)):
                ws.append(list(row))
            else:
                ws.append([str(row)])
    elif body:
        ws.append(["Notes"])
        for block in _paragraphs_from_body(body):
            for line in block.split("\n"):
                ws.append([line])
    else:
        ws.append(["Donna deliverable"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def produce_pptx(*, title: str = "Donna deck", body: str = "", slides: list[dict] | None = None) -> bytes:
    """Build a simple .pptx. slides: [{title, body|bullets}] or body split into slides."""
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    # Use blank layout then add textboxes for predictable local produce.
    blank = prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[0]

    def _add_slide(slide_title: str, lines: list[str]) -> None:
        slide = prs.slides.add_slide(blank)
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(8.8), Inches(1.2))
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = (slide_title or "Slide").strip() or "Slide"
        p.font.size = Pt(28)
        p.font.bold = True
        body_box = slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(8.8), Inches(5.2))
        btf = body_box.text_frame
        btf.word_wrap = True
        first = True
        for line in lines or [""]:
            para = btf.paragraphs[0] if first else btf.add_paragraph()
            first = False
            para.text = line
            para.font.size = Pt(18)
            para.level = 0

    slide_specs = list(slides or [])
    if not slide_specs:
        blocks = _paragraphs_from_body(body)
        if not blocks:
            slide_specs = [{"title": title or "Donna deck", "body": ""}]
        else:
            slide_specs = [{"title": title or "Donna deck", "body": blocks[0]}]
            for block in blocks[1:]:
                slide_specs.append({"title": "", "body": block})

    for spec in slide_specs:
        if not isinstance(spec, dict):
            _add_slide(title or "Slide", [str(spec)])
            continue
        st = str(spec.get("title") or title or "Slide")
        bullets = spec.get("bullets")
        if isinstance(bullets, list) and bullets:
            lines = [str(b) for b in bullets]
        else:
            raw = str(spec.get("body") or spec.get("content") or "")
            lines = [ln for ln in raw.replace("\r\n", "\n").split("\n")] if raw else [""]
        _add_slide(st, lines)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _replace_in_text(text: str, fields: dict[str, str]) -> str:
    if not text or not fields:
        return text or ""

    def repl(match: re.Match[str]) -> str:
        key = match.group(1) or match.group(2) or ""
        if key in fields:
            return str(fields[key])
        # case-insensitive fallback
        lower = {k.lower(): v for k, v in fields.items()}
        if key.lower() in lower:
            return str(lower[key.lower()])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(repl, text)


def fill_docx_template(template_bytes: bytes, fields: dict[str, str] | None = None) -> bytes:
    """Fill {{key}} / {key} placeholders in a DOCX template (Library Form-Template).

    MIT-clean path via python-docx — no docxtpl / closed packs.
    """
    from docx import Document

    fields = {str(k): str(v) for k, v in (fields or {}).items()}
    doc = Document(io.BytesIO(template_bytes))

    def walk_paragraphs(paragraphs) -> None:
        for p in paragraphs:
            if not p.text:
                continue
            replaced = _replace_in_text(p.text, fields)
            if replaced == p.text:
                continue
            # Replace full paragraph text while keeping a single run when possible.
            if p.runs:
                p.runs[0].text = replaced
                for run in p.runs[1:]:
                    run.text = ""
            else:
                p.add_run(replaced)

    walk_paragraphs(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                walk_paragraphs(cell.paragraphs)
    for section in doc.sections:
        walk_paragraphs(section.header.paragraphs)
        walk_paragraphs(section.footer.paragraphs)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def produce_csv(
    *,
    title: str = "Donna export",
    body: str = "",
    rows: list[list[Any]] | None = None,
    headers: list[str] | None = None,
) -> bytes:
    """Build a UTF-8 CSV (Matter Output). body alone becomes a single Notes column."""
    import csv

    buf = io.StringIO()
    writer = csv.writer(buf)
    if headers:
        writer.writerow([str(h) for h in headers])
    if rows:
        for row in rows:
            if isinstance(row, dict):
                if headers:
                    writer.writerow([row.get(h, "") for h in headers])
                else:
                    writer.writerow([str(v) for v in row.values()])
            elif isinstance(row, (list, tuple)):
                writer.writerow(list(row))
            else:
                writer.writerow([str(row)])
    elif body:
        if not headers:
            writer.writerow(["Notes"])
        for block in _paragraphs_from_body(body):
            for line in block.split("\n"):
                writer.writerow([line])
    else:
        writer.writerow([(title or "Donna export").strip() or "Donna export"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM for Excel-friendly CSV


def produce_office(
    *,
    kind: str = "docx",
    title: str = "Donna deliverable",
    body: str = "",
    filename: str = "",
    pins: list[dict] | None = None,
    rows: list[list[Any]] | None = None,
    headers: list[str] | None = None,
    slides: list[dict] | None = None,
    template_bytes: bytes | None = None,
    fields: dict[str, str] | None = None,
) -> tuple[bytes, str, str]:
    """Return (bytes, mime, filename) for a local Office artifact."""
    fmt = normalize_kind(kind, filename=filename) or "docx"
    name = office_filename(filename or title or "deliverable", fmt)
    if template_bytes and fmt == "docx":
        data = fill_docx_template(template_bytes, fields)
        return data, mime_for(fmt), name
    if template_bytes and fmt != "docx":
        raise ValueError("Library Form-Template fill supports DOCX only")
    if fmt == "xlsx":
        data = produce_xlsx(title=title or name, body=body, rows=rows, headers=headers)
    elif fmt == "pptx":
        data = produce_pptx(title=title or name, body=body, slides=slides)
    elif fmt == "csv":
        data = produce_csv(title=title or name, body=body, rows=rows, headers=headers)
    else:
        data = produce_docx(title=title or name, body=body, pins=pins)
    return data, mime_for(fmt), name
