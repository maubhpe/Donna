---
id: redline_docx
name: Redline DOCX
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [redline_docx]
---

# Redline DOCX

Apply firm-position edits to a source `.docx` as OOXML tracked changes
(`w:del` / `w:ins`). Writes `redline.docx` to matter outputs only — never
mutates original vault files. Closed tool. No network. No conversion SaaS.
