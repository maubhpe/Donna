# Donna documentation

Short index for product install and operations. All paths assume localhost, a private network, and/or Docker.

**User-facing product surfaces:** root [README](../README.md). Internal product-ui notes: [internal/product-ui.md](internal/product-ui.md) (not linked from root README).

**What changed in each version:** [internal/CHANGELOG.md](internal/CHANGELOG.md). Older notes kept for history are in [archive/](archive/) (not live rules).

| Doc | Topic |
|-----|--------|
| [internal/CHANGELOG.md](internal/CHANGELOG.md) | What changed in each version, plus the cut log |
| [internal/product-rules.md](internal/product-rules.md) | Product rules: roles, who sees what, composer chips, hard stops, licences, Reviewer checks |
| [internal/product-ui.md](internal/product-ui.md) | How each screen works today (internal; not on root README) |
| [internal/TEAM.md](internal/TEAM.md) | Team process: workbench, git, versioning, talk path, working rules |
| [internal/definitions.md](internal/definitions.md) | Living glossary: terms, locked names, and words not to use |
| [internal/reuse.md](internal/reuse.md) | Reuse registry |
| [../packages/tools/README.md](../packages/tools/README.md) | System Tool packs layout (Admin) |
| [../packages/skills/README.md](../packages/skills/README.md) | Firm Skills loader (Admin) |
| [install-docker.md](install-docker.md) | Install with Docker Compose |
| [install-ubuntu.md](install-ubuntu.md) | Native install on Ubuntu/Debian |
| [install-pcai.md](install-pcai.md) | Import on HPE PCAI |
| [configuration.md](configuration.md) | Runtime config (donna-run) and templates |
| [architecture.md](architecture.md) | Components and data flow |
| [api-surfaces.md](api-surfaces.md) | Developer `/v1` notes (relocated from root README) |
| [word-addin.md](word-addin.md) | Sideload the local Word add-in |
| [specs/workflows-scaffold.md](specs/workflows-scaffold.md) | Workflows canvas product note |

Defaults: local S3-compatible store (MinIO). Optional online stays off until enabled.
