---
id: write_deliverable
name: Write deliverable
version: 1.1.0
enabled_default: true
requires_egress: false
tools: [write_output, edit_output, produce_office]
license: MIT
---

# Write deliverable

Write outputs into the matter output folder (markdown notes and Office files). The sandbox may write outputs only, not original documents.

When the lawyer asks to **Draft DOCX**, fill a Library Form-Template, or produce DOCX / XLSX / PPTX, call `produce_office` (or `write_output` with a `.docx` / `.xlsx` / `.pptx` filename). Bytes are built locally with python-docx / openpyxl / python-pptx — no Graph, no conversion SaaS, no docxtpl.

`produce_office` arguments:
- `format`: `docx` | `xlsx` | `pptx`
- `filename`, `title`, `content`
- `template_item_id` + `fields` for Library Form-Template fill (`{{key}}` placeholders)
- `source`: `content` (default) or `last_answer` to export the latest assistant reply as DOCX

The tool result includes `download_url` and `filename`. Mention the filename in your reply; the UI shows a download chip on that message.

Finished Word files can also be rebuilt through Donna `/v1/outputs/{id}/docx` when the object store is empty. Prefer storing bytes when the local object store is available.
