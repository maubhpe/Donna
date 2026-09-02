---
id: search_vault
name: Search vault
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [vault_search, grep_files]
---

# Search vault

Hybrid keyword and vector search over matter chunks. Return locators (file, page/span) so citations can be attached. Closed tool: no web egress.
