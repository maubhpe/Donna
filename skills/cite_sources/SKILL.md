---
id: cite_sources
name: Cite sources
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [cite]
---

# Cite sources

Attach quote locators to answers that used the vault. Every vault-grounded claim must cite a file and span. Closed tool.

Emits a vault pin: file_id, chunk_id or ordinal, start/end when the chunk stored offsets, and a snippet. Missing offsets still pin to file + chunk. No network.
