# Donna documentation

Short index for product install and operations. All paths assume localhost, a private network, and/or Docker.

**Upgrade progress source of truth:** [update-status.md](update-status.md) — what is done, pending, or Test Pending / Not Performed.
**Upgrade execution spec:** [upgrade-instructions.md](upgrade-instructions.md) — phase contracts and stop rules. Verify pending work in `update-status.md`, not the Progress table inside the spec.

| Doc | Topic |
|-----|--------|
| [update-status.md](update-status.md) | Live upgrade progress (done / pending / Test Pending) |
| [upgrade-instructions.md](upgrade-instructions.md) | Agent-operable upgrade spec (harness, review tables, UI, playbooks) |
| [install-docker.md](install-docker.md) | Install with Docker Compose |
| [install-ubuntu.md](install-ubuntu.md) | Native install on Ubuntu/Debian |
| [install-pcai.md](install-pcai.md) | Import on HPE PCAI |
| [configuration.md](configuration.md) | Runtime config (donna-run) and templates |
| [architecture.md](architecture.md) | Components and data flow |
| [product-ui.md](product-ui.md) | Operator UI notes (human product surfaces) |
| [api-surfaces.md](api-surfaces.md) | Developer `/v1` notes (relocated from root README) |
| [word-addin.md](word-addin.md) | Sideload the local Word add-in |

Defaults: local S3-compatible store (MinIO), not AWS. Optional online stays off until enabled. Native listen is app.bind (127.0.0.1). Next.js UI on 127.0.0.1:3001 (apps/web-next); installers may also start the Python Uvicorn web process.
