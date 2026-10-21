# Donna web (Next.js)

App Router UI for Donna. After Docker install, open **http://127.0.0.1:3000** (or your configured bind/web port) and sign in. The Compose `web` service builds and serves this app — no separate Node process for normal use.

## Optional local Node (contributors)

From this directory, after installing packages: `npm run start` (`scripts/start-native.sh`) takes host and port from `donna.yaml` the way the API does — host from `DONNA_CONTAINER_BIND` / `APP__BIND` / `app.bind`, port from `APP__WEB_PORT` / `PORT` / `app.web_port` (default **127.0.0.1:3000**); `npm run dev` binds **127.0.0.1:3001**.

Browser calls same-origin `/v1/`. `next.config.mjs` rewrites that prefix to `DONNA_API_ORIGIN` when allowed:

- **Host / unset:** defaults to `http://127.0.0.1:8080` (loopback).
- **Compose:** `DONNA_API_ORIGIN=http://api:8080` (Docker DNS + private/RFC1918 allowlist).
- Public cloud hosts are refused (fail closed). Empty or invalid values fail closed.

Do not set a public `DONNA_API_ORIGIN`. Telemetry stays off (`NEXT_TELEMETRY_DISABLED=1` in Compose/image).

## Auth

Cookie plus CSRF, talking to FastAPI:

- POST /v1/auth/login body email and password
- GET /v1/auth/me
- PATCH /v1/auth/me body display_name (local profile)
- POST /v1/auth/password body current_password + new_password (local only; other sessions cleared)
- POST /v1/auth/logout

Session cookie donna_session (HttpOnly). CSRF cookie donna_session_csrf is sent as X-CSRF-Token on non-GET requests. credentials include.

Login is /login. After a successful login the shell goes to /. Nav is Home and Matters only.

## Not in v0.1

No Tailwind. No CDN fonts or analytics. No Graph, Better Auth, Google/X, or public OAuth. No slogans.

## Matters and Matter Home (ul-2)

- **Matters** list: search by title/client/metadata; create; row menu for Edit / Delete (confirm) / Matter home.
- Primary row open sets the matter chip and focuses **Legal Assistant**.
- **Matter Home** (`?pane=matter&matter=…`): Overview · Docs · Assistant · Runs — short empty copy, status chip in the header.
- **Recent Matters** shows up to 20 IDs from `donna.recentMatterIds` localStorage.
- Rail **Search** submits to `/?pane=matters&q=…`. Local `/v1` only; vault upload still held.

## Libraries

- **Libraries** is shared firm knowledge (legislation, forms, precedents) — not a matter-vault file browser.
- Promote from Legal Assistant → scrub → single human **Approve** / **Reject** for anyone with matter access. No partner theatre. Pending is never shown as published. Published items stay shelf-only until indexing is enabled.
- Case files live on a Matter (Docs), not in Libraries.
- General vault upload remains held; local-only; no AGPL.

## Assistant History

- Lists `GET /v1/conversations` (visible matters only); optional client filter by title/matter/model.
- Select a thread to preview `GET /v1/conversations/{id}/messages`.
- **Continue in Legal Assistant** sets `/?matter=…&convo=…` so home resumes that thread (existing plan-then-approve chat).
- No new backend; no vault upload; loopback `/v1` only.

## Workflows

- Lists `GET /v1/workflows` with name, enabled/disabled, and step count; client filter.
- Select a row for `GET /v1/workflows/{id}` detail (ordered steps: skill / tabular_review).
- **Run** uses `POST /v1/workflows/{id}/run` with `{ matter_id }` against an existing matter — disabled workflows and missing matter fail closed.
- Empty states when no workflows / no matters; no new backend, no vault upload, loopback `/v1` only.

## Review Tables

- Matter picker → `GET /v1/matters/{matter_id}/review-tables` (name + column count); client filter.
- Select a table for `GET /v1/review-tables/{id}` detail (columns + pivoted rows).
- **New table** uses `POST /v1/matters/{matter_id}/review-tables` with default Extract / Risk schema.
- **Run stub** → `POST /v1/review-tables/{id}/run`; **Export CSV** → `GET /v1/review-tables/{id}/export`.
- Empty states when no matters / no tables / no rows; existing `/v1` only; no AGPL paste; vault upload still held.

## Administration cards

- **Model Providers**, **Storage**, and **Knowledge** panes: collapsed cards show name + light status; pencil expands the existing inline editor; **New** opens the create form. Providers create/edit: Name / URL / Key only (rename persisted); Chat/Embed dropdowns removed; discover registers all models.
- **Models** pane (Administration, between Model Providers and Object Storage): no New button. Pane title is **Models** (empty state still invites adding a Model Provider — **Add a Model Provider to access Models**). One chip / column per Assistant / Worker / Embedder; enable **models** with On/Off and All/None (auto-save; models off until toggled). No provider-level enable toggle — configured providers are treated as available. Assistant allows any combo plus All/None per provider; Worker and Embedder are single-select (embedder warns before changing). Legal Assistant robot picker lists Assistant-enabled models as `Provider Name - Model`.
- Reuses `GET/POST/PATCH/DELETE /v1/admin/providers` (+ `/test`, `/{id}/discover`), `GET`/`PATCH /v1/admin/models`, `GET /v1/models/assistant`, `GET/PUT /v1/admin/s3` (+ `/test`), `GET/PUT /v1/admin/vector` (+ `/test`). Test/Discover remain fail-closed allowlist on the API.
- Security egress Admin not changed this phase (fail-closed `assert_allowed` remains). No AGPL; vault upload still held.

## Profile / password

- Profile pane: editable display name via `PATCH /v1/auth/me`.
- Change password via `POST /v1/auth/password` (current + new); local auth only; other sessions cleared.
- Agents / Skills / Settings shortcuts remain on the profile surface. No OIDC/IdP.

## Users / Groups

- Replace read-only Users/Groups with create/edit against existing `GET/POST /v1/users`, `PUT /v1/users/{id}/roles`, `GET /v1/roles`, `GET/POST /v1/groups`, and group member add/remove.
- New user default role is `lawyer` (from `/v1/roles` only — no invented privileged roles).
- Business Unit and AI Tokens: disabled TBD placeholders (no backend).
- Security Admin / egress toggles not added; leave fail-closed allowlist alone.

## Users / RBAC

- Users/Groups admin pane: create user (email, display name, password, roles defaulting to **lawyer**), edit roles, create groups, add/remove members via `/v1/users`, `/v1/users/{id}/roles`, `/v1/groups`, membership routes.
- Do not elevate Lawyer by default. Business Unit / AI Tokens omitted (TBD). Security Admin egress untouched (fail-closed).

## Command Center

- Admin-only shell against local `/v1/admin/usage/summary` (window week|month|quarter; optional user_id/group_id/model_name). No egress analytics; chart cards deferred to later cuts.

Command Center (admin): Top Power Users and Active Users history from local `/v1/admin/usage/by-user` and `/v1/admin/usage/active-users` (display_name + ids; no email/prompt egress).

Command Center (admin): Matters managed/resolved + Files per Matter from local /v1/admin/usage/matters-overview, /files-per-matter, /by-matter (titles/ids only; no vault bytes).

Command Center: `app_admin`-only role gate (URL bounce + API 403); local CSV via `GET /v1/admin/usage/export.csv` (browser download, no phone-home).
