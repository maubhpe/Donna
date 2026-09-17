---
id: http
name: Generic HTTP
version: 1.0.0
enabled_default: false
requires_egress: true
tools: [http]
---

# Generic HTTP

Admin-gated. Off by default. Issue HTTP requests via a configured connector endpoint
only when enabled under System Tools. Destinations must pass the fail-closed egress allowlist.
