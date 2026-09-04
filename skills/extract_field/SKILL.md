---
id: extract_field
name: Extract field
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [extract_field, verify_span]
---

# Extract field

Pull a quoted answer from one vault file for a review-table column.
Closed tools only. No network.

Rules:

1. Search **that file only**.
2. Return `{answer, quote, start, end}`.
3. `verify_span` must confirm the quote exists in the retrieved text (normalized whitespace).
4. If the quote cannot be verified, the cell is `not found`. Never invent.

Live model-assisted extract (Ollama) is optional later. The default path is deterministic over local text.
