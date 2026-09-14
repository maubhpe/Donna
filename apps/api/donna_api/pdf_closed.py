"""CONST-T2 closed PDF helpers (MIT/BSD/Apache stack only: pypdf + pypdfium2)."""

from __future__ import annotations

import io
import re
from typing import Any


PDF_MIME = "application/pdf"
PNG_MIME = "image/png"

_LIBRARY_PATH_RE = re.compile(r"(^|/)library(/|$)", re.IGNORECASE)


def is_library_path(path: str | None) -> bool:
    """True when a path/object key targets the Library shelf lane."""
    raw = (path or "").strip().replace("\\", "/")
    if not raw:
        return False
    lowered = raw.lower()
    if _LIBRARY_PATH_RE.search(lowered):
        return True
    return False


def assert_not_library_path(path: str | None, *, label: str = "path") -> None:
    if is_library_path(path):
        raise ValueError(f"{label} rejects Library lane writes/reads for fill: {path}")


def inspect_pdf_bytes(data: bytes) -> dict[str, Any]:
    """Return AcroForm field names/types/values via pypdf (BSD)."""
    from pypdf import PdfReader

    if not data:
        raise ValueError("empty PDF bytes")
    reader = PdfReader(io.BytesIO(data))
    raw = reader.get_fields() or {}
    fields: list[dict[str, Any]] = []
    for name, meta in raw.items():
        if meta is None:
            fields.append({"name": str(name), "type": "", "value": ""})
            continue
        if isinstance(meta, dict):
            ft = str(meta.get("/FT") or meta.get("ft") or "")
            val = meta.get("/V")
            if val is None:
                val = meta.get("value")
            fields.append(
                {
                    "name": str(name),
                    "type": ft.replace("/", "") if ft else "",
                    "value": "" if val is None else str(val),
                }
            )
        else:
            fields.append({"name": str(name), "type": "", "value": str(getattr(meta, "value", "") or "")})
    text_fields = reader.get_form_text_fields() or {}
    return {
        "page_count": len(reader.pages),
        "field_count": len(fields),
        "fields": fields,
        "text_fields": {str(k): ("" if v is None else str(v)) for k, v in text_fields.items()},
    }


def fill_pdf_bytes(data: bytes, fields: dict[str, Any] | None) -> bytes:
    """Fill AcroForm values with pypdf; return new PDF bytes."""
    from pypdf import PdfReader, PdfWriter

    if not data:
        raise ValueError("empty PDF bytes")
    field_map = {str(k): ("" if v is None else str(v)) for k, v in (fields or {}).items()}
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter(clone_from=reader)
    if field_map and writer.pages:
        # Apply on each page that may host widgets; pypdf ignores unknown names.
        for page in writer.pages:
            try:
                writer.update_page_form_field_values(page, field_map)
            except Exception:
                continue
        try:
            writer.set_need_appearances_writer(True)
        except Exception:
            pass
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def render_pdf_page_bytes(data: bytes, page_index: int = 0, scale: float = 1.5) -> bytes:
    """Rasterize one PDF page to PNG via pypdfium2 (Apache/BSD)."""
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover - dep listed in requirements
        raise RuntimeError("PDF page renderer not configured (install pypdfium2)") from exc
    if not data:
        raise ValueError("empty PDF bytes")
    idx = int(page_index or 0)
    if idx < 0:
        raise ValueError("page_index must be >= 0")
    sc = float(scale or 1.5)
    if sc <= 0 or sc > 4:
        raise ValueError("scale must be in (0, 4]")
    doc = pdfium.PdfDocument(data)
    try:
        if idx >= len(doc):
            raise ValueError(f"page_index {idx} out of range (pages={len(doc)})")
        pil = doc[idx].render(scale=sc).to_pil()
    finally:
        doc.close()
    out = io.BytesIO()
    pil.save(out, format="PNG")
    return out.getvalue()


def make_acroform_pdf(fields: dict[str, str] | None = None) -> bytes:
    """Test helper: blank page + simple text AcroForm fields (pypdf only)."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        BooleanObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    annots = ArrayObject()
    field_refs = ArrayObject()
    y = 330
    for name, value in (fields or {"client_name": ""}).items():
        field = DictionaryObject()
        field.update(
            {
                NameObject("/FT"): NameObject("/Tx"),
                NameObject("/T"): TextStringObject(str(name)),
                NameObject("/V"): TextStringObject("" if value is None else str(value)),
                NameObject("/Rect"): ArrayObject(
                    [NumberObject(50), NumberObject(y - 30), NumberObject(300), NumberObject(y)]
                ),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/F"): NumberObject(4),
                NameObject("/P"): page.indirect_reference,
            }
        )
        ref = writer._add_object(field)
        annots.append(ref)
        field_refs.append(ref)
        y -= 40
    page[NameObject("/Annots")] = annots
    acro = DictionaryObject(
        {
            NameObject("/Fields"): field_refs,
            NameObject("/NeedAppearances"): BooleanObject(True),
        }
    )
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(acro)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()
