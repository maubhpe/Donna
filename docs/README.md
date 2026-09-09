# Donna documentation

Short index for product install and operations. All paths assume localhost, a private network, and/or Docker.

**Lawyer / operator product surfaces:** root [README](../README.md) and [product-ui.md](product-ui.md) (currency for chips, Library multi-select, Workflows canvas, Office produce).

**Tip stub:** [update-status.md](update-status.md) — short shipped posture. Historical workforce checklist: [archive/update-status-2026-09-04.md](archive/update-status-2026-09-04.md).

| Doc | Topic |
|-----|--------|
| [product-ui.md](product-ui.md) | Operator UI notes (human product surfaces) |
| [update-status.md](update-status.md) | Short current-tip stub |
| [upgrade-instructions.md](upgrade-instructions.md) | Historical upgrade execution spec (bannered) |
| [install-docker.md](install-docker.md) | Install with Docker Compose |
| [install-ubuntu.md](install-ubuntu.md) | Native install on Ubuntu/Debian |
| [install-pcai.md](install-pcai.md) | Import on HPE PCAI |
| [configuration.md](configuration.md) | Runtime config (donna-run) and templates |
| [architecture.md](architecture.md) | Components and data flow |
| [api-surfaces.md](api-surfaces.md) | Developer `/v1` notes (relocated from root README) |
| [word-addin.md](word-addin.md) | Sideload the local Word add-in |
| [specs/workflows-scaffold.md](specs/workflows-scaffold.md) | Workflows canvas product note |

Defaults: local S3-compatible store (MinIO), not AWS. Optional online stays off until enabled. Native listen is app.bind (127.0.0.1). Next.js UI on 127.0.0.1:3001 (apps/web-next); installers may also start the Python Uvicorn web process.
