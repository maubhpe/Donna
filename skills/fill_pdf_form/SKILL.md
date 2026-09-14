---
id: fill_pdf_form
name: Fill PDF form
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [fill_pdf_form]
license: MIT
---

# Fill PDF form

Fill PDF AcroForm fields and save the result as a **Matter Output** only (`{matter_id}/outputs/…`).

**Locks**
- Never write to the Library lane.
- Reject Library paths for `dest_path` / filename hints.
- Use `inspect_pdf_form` first when field names are unknown.
