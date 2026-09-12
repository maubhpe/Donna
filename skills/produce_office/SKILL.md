---
id: produce_office
name: Produce Office
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [produce_office]
license: MIT
---

# Produce Office

Produce DOCX / XLSX / PPTX / CSV Matter Outputs, including **Library Form-Template fill**.

When the lawyer asks in natural language to fill a form, use a Forms Library template, Draft DOCX, or produce a spreadsheet/deck — call `produce_office` (aliases: `draft_docx`, `draft_office`, `fill_form`, `fill_template`). Do not require the lawyer to name the tool.

Arguments:
- `format`: `docx` | `xlsx` | `pptx` | `csv`
- `filename`, `title`, `content`
- `template_item_id` **or** `template_name` / `template_filename` (e.g. `form_f8`) for Library Form-Template fill (`{{key}}` placeholders). Matter fields (`matter_title`, `client_name`, aliases) merge automatically; explicit `fields` override.
- `source`: `content` (default) or `last_answer`
- `rows` / `headers` for XLSX or CSV

**Locks**
- Filled / produced files land as Matter Outputs only (`{matter_id}/outputs/…`).
- Never write back to Library.
- Cite the Library template filename when a Form-Template was used, then the Matter Output filename.
