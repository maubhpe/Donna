---
id: web_search
name: Web search
version: 1.0.0
enabled_default: false
requires_egress: true
tools: [web_search]
---

# Web search

Admin-gated. Off by default. Query a configured search endpoint only when enabled
under System Tools with an endpoint, and the destination passes fail-closed egress.
