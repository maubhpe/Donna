---
id: firm-compare
name: Compare
version: 1.0.0
scope: firm
enabled_default: true
requires_egress: false
closed: true
tools: []
---

# Compare

Firm Compare Skill for Review Tables. Matter File is the subject; a Library document is the check only (not equal-weight enrich).

For each column question, compare the Matter File reading to the chosen Library document and return one of:

- **agree** — both sides support the same reading, with verified quotes and places on both sides
- **challenge** — Library raises a different point or cannot confirm the Matter reading
- **negate** — Library contradicts the Matter reading

Always include verified quotes and human places on both sides when available. Never invent text. When neither side has a verified cite, leave the cell as not found (no-cite). Closed — no network tools.
