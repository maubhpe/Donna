---
id: fetch_url
name: Fetch URL
version: 1.0.0
enabled_default: false
requires_egress: true
tools: [fetch_url, http_fetch]
---

# Fetch URL

Admin-gated. Off by default. HTTP GET a remote URL only when enabled under System Tools
with an endpoint (or absolute URL), and the destination passes the fail-closed allowlist.
