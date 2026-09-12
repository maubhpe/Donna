---
id: write_deliverable
name: Write deliverable
version: 1.2.0
enabled_default: true
requires_egress: false
tools: [write_output, edit_output, produce_office]
license: MIT
---

# Write deliverable

Write outputs into the **Matter** output folder (markdown notes and Office files). The sandbox may write Matter Outputs only — never mutate Library shelf bytes.

When the lawyer asks to **Draft DOCX**, fill a Library Form-Template, or produce DOCX / XLSX / PPTX / CSV, call `produce_office` (or `write_output` with a matching filename). Bytes are built locally with python-docx / openpyxl / python-pptx / csv — no Graph, no conversion SaaS, no docxtpl.

`produce_office` arguments:
- `format`: `docx` | `xlsx` | `pptx` | `csv`
- `filename`, `title`, `content`
- `template_item_id` + `fields` for Library Form-Template fill (`{{key}}` placeholders). Matter context (`matter_title`, `client_name`, aliases) is merged automatically; your `fields` override.
- `source`: `content` (default) or `last_answer` to export the latest assistant reply as DOCX
- `rows` / `headers` for XLSX or CSV grids

**Locks**
- Filled / produced files land as Matter Outputs (`{matter_id}/outputs/…`).
- Library = templates/sources only — do not write back to Library.
- In the reply, cite the Library template filename when a Form-Template was used, then the Matter Output filename. The UI shows a download chip on that message.

Finished Word files can also be rebuilt through Donna `/v1/outputs/{id}/docx` when the object store is empty. Prefer storing bytes when the local object store is available.
