---
id: write_deliverable
name: Write deliverable
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [write_output, edit_output]
---

# Write deliverable

Write outputs into the matter output folder (markdown notes and later Office files). The sandbox may write outputs only, not original documents.

Finished Word files are built locally (stdlib OOXML) and downloaded through Donna `/v1`. Bytes go to the allowlisted object store. The sandbox still writes output rows only; it does not call conversion SaaS or Graph.

