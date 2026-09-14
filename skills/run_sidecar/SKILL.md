---
id: run_sidecar
name: Run sidecar
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [run_sidecar]
license: MIT
---

# Run sidecar

Run an **allowlisted** local sidecar binary via argv list (no shell string). Default allowlist starts with `docling`. Empty allowlist denies all. Network off. Bash / bash_sandbox stay forever forbidden.
