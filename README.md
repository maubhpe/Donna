# Donna

Donna is a **local-only** legal work application. It helps teams work matters with a vault, cited assistants, specialist workers, and optional Word insert/cite - on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

## What you get

| Area | Role |
|------|------|
| **API** (`apps/api`) | Auth, matters, vault, assistants, admin, `/v1` HTTP API |
| **Worker** (`apps/worker`) | Background jobs for long-running specialist work |
| **Web (Python)** (`apps/web`) | Lightweight web process (installers may start it) |
| **Web (Next.js)** (`apps/web-next`) | Primary UI against `/v1` |
| **Office** (`apps/office`, `apps/word-addin`) | Local Office.js task pane (no M365 cloud) |
| **Packages** | Shared libraries, harness, skills, connectors |
| **Skills** (`skills/`) | On-disk skills for the closed-tool sandbox |
| **Deploy** (`deploy/`) | Compose, Dockerfiles, installers, Helm/PCAI recipes |
| **Config templates** (`config/`) | Examples only - not live settings |

Defaults: private network mode, fail-closed outbound allowlist, no public AI endpoint by default, local object storage (MinIO-style, not AWS), local vector store (Qdrant), API on loopback (`127.0.0.1`).

## Install with Docker (default)

Prerequisites: Docker Engine and the Compose plugin.

```bash
./deploy/install-docker.sh
```

Or on Ubuntu/Debian:

```bash
./deploy/install.sh
# or: sudo ./deploy/install.sh
```

**On first install, Donna creates an instance settings directory for this machine** (separate from the product source). It is filled from the in-repo examples, and may also use environment variables, ask you interactively for a few values, or tell you which files to review. You can change those settings later (config file and/or Admin UI). Live passwords and keys stay in that instance directory - they are never part of the shared product source.

The installer does not overwrite an existing instance config, does not wipe data volumes, and does not download model weights automatically. The first image build may still need base images and packages from your network unless you mirrored them.

Details: `docs/install-docker.md`, `docs/install-ubuntu.md`, `docs/configuration.md`.

## Install without Docker (native)

Provide Postgres, Redis, local object storage, and Qdrant yourself (or point at private services you already run). Run the native install path in `docs/install-ubuntu.md`. Same rule: instance settings are created/updated at install time, then editable later.

## Quick API check (after install)

With instance settings in place and dependencies available:

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

## Next.js UI

**Password change:** `POST /v1/auth/password` revokes other Session rows and keeps the current cookie session.

**Users / RBAC:** admins create/edit users (default role Lawyer) and groups via `/v1/users` and `/v1/groups`. Security egress stays fail-closed; no Lawyer elevation by default.


From `apps/web-next`, install Node dependencies and start the Next.js app on `127.0.0.1:3001`. Point it at your local API (see `apps/web-next/README.md`).

**Left navigation (primary rail):** Legal Assistant, Matters, Libraries, Workflows, Review Tables, then Recent Matters and Assistant History. Admins still see the Administration group. Agents and Skills remain reachable from the profile / Settings menu (not on the primary rail).

**Legal Assistant home:** compose and plan-then-approve chat; upload files into the current Legal Assistant matter vault; pick an enabled workflow to seed the composer; four quick actions (Cite sources, Search vault, Read matter files, Write deliverable) that send closed-tool skill prompts — no web_search, fetch_url, or external upload.

**Matters:** browse and open matters from `/v1/matters` (title + client); create a matter from the same pane; filter client-side by title/client. The rail magnifying glass searches your matters and opens the Matters pane with results.

**Recent Matters:** up to 20 matters you recently opened in this browser (localStorage). Server `last_opened_at` can follow later.

**Assistant History:** list past chat threads from `GET /v1/conversations` (filter + message preview); Continue opens Legal Assistant on that matter/conversation. Existing `/v1` only.

**Workflows:** list `/v1/workflows` (name, enabled, step count); open detail via `GET /v1/workflows/{id}`; run on a matter with `POST /v1/workflows/{id}/run` (existing endpoints only; fail closed when disabled or missing matter).

**Review Tables:** matter-scoped list via `GET /v1/matters/{id}/review-tables`; open detail with `GET /v1/review-tables/{id}`; create with `POST …/review-tables` (default Extract/Risk schema); stub run `POST …/run`; CSV export `GET …/export`. Empty states for no matters / no tables / no rows — existing `/v1` only; no extraction rewrite.

**Command Center:** admin-only (Administration → Command Center). Chat/orchestrate writes local Postgres `usage_events` (model id, tokens in/out, user/group/BU nullable, matter_id — no prompts, completions, vault bytes, or secrets). Aggregates via `GET /v1/admin/usage/*` with windows `week` | `month` | `quarter` (summary, by-user, by-group, by-model, by-business-unit, active-users). Shell shows summary filters plus Top Power Users and Active Users history (`display_name` + ids; no email), and Matters managed/resolved + Files per Matter (`/matters-overview`, `/files-per-matter`, `/by-matter` — titles/ids only; no vault bytes). No egress analytics SDK; CSV later.

**Administration cards:** Model Providers, Storage, and Knowledge use collapsed cards (name + light status; pencil expands the existing editor; New opens the create form). Test/Discover stay on existing fail-closed allowlisted `/v1/admin/*` endpoints. **Users/Groups:** create/edit against `/v1/users`, `/v1/roles`, `/v1/groups` (default role Lawyer); Business Unit / AI Tokens shown as disabled TBD placeholders. Security egress Admin left fail-closed (no UI change).

**Profile / password:** Profile pane shows email and editable display name (`PATCH /v1/auth/me`); Change password uses local auth only (`POST /v1/auth/password` with current + new). No OIDC/IdP. Agents and Skills stay reachable from the profile / Settings menu.

**Libraries:** browse matter vault files (selectable matter or all-matters firm list) via existing `/v1/matters/{id}/files`, with light preview/download through `/v1/files/{id}/content` and `/download`. Empty states when no files or object store unset; no general vault upload in this cut (upload remains in Legal Assistant).

## More docs

- [Docker Compose install](docs/install-docker.md)
- [Ubuntu / Debian install](docs/install-ubuntu.md)
- [Configuration](docs/configuration.md)
- [Architecture](docs/architecture.md)
- [Word add-in](docs/word-addin.md)
- [HPE PCAI](docs/install-pcai.md)

## License

Apache-2.0 for Donna original code. Do not paste AGPL sources into this tree.

Command Center (cc-6): `app_admin`-only role gate (URL bounce + API 403); local CSV via `GET /v1/admin/usage/export.csv` (browser download, no phone-home).
