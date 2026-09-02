# Donna web (Next.js)

v0.1 App Router TypeScript shell. Product name in the UI is Donna.

Python apps/web/donna_web is still the live production UI until cutover. This directory is source only.
Do not start a dev server unless that gate is lifted.
Node package install is still gated.

## Later (gated)

From this directory, after install is allowed: install Node packages, then run the package.json dev script.

The dev script binds 127.0.0.1:3001. Python web stays on its own port.
Browser calls same-origin /v1/ . next.config.mjs rewrites that prefix to the loopback API at 127.0.0.1 port 8080, or DONNA_API_ORIGIN when it is loopback. Public hosts are refused.

Do not set a public DONNA_API_ORIGIN. Native bind stays 127.0.0.1.

## Auth

Cookie plus CSRF, same as apps/web/donna_web/ui.html talking to FastAPI:

- POST /v1/auth/login body email and password
- GET /v1/auth/me
- PATCH /v1/auth/me body display_name (local profile)
- POST /v1/auth/password body current_password + new_password (local only; other sessions cleared)
- POST /v1/auth/logout

Session cookie donna_session (HttpOnly). CSRF cookie donna_session_csrf is sent as X-CSRF-Token on non-GET requests. credentials include.

Login is /login. After a successful login the shell goes to /. Nav is Home and Matters only.

## Not in v0.1

No Tailwind. No CDN fonts or analytics. No Graph, Better Auth, Google/X, or public OAuth. No slogans. Python donna_web is not overwritten.

## Matters and Recent Matters (phase 3)

- **Matters** pane lists `/v1/matters` with title and client; open on click; create via the in-pane form (same fields as New Matter). Client-side search filters the list. Empty states explain next steps.
- **Recent Matters** shows up to 20 IDs from `donna.recentMatterIds` localStorage (via `lib/recents.ts`), matched against the loaded matters list.
- Rail **Search** (magnifying glass) submits to `/?pane=matters&q=…` — Matters-scoped title/metadata filter only; still loopback `/v1`.
- Delete/archive is not exposed in the UI in this cut (API hard-delete exists; soft-delete can wait).

## Libraries (phase 4)

- **Libraries** replaces the Vaults placeholder: browse vault files already stored per matter.
- **Matter vault** — pick a matter, list `GET /v1/matters/{matter_id}/files`.
- **All matters** — firm-wide browse by calling the same list endpoint for each visible matter (no new backend).
- **Preview / Download** — `GET /v1/files/{file_id}/content` and `GET /v1/files/{file_id}/download` (signed URL). Skip awkward cases; errors fail closed.
- **Empty states** — no matters, no files, or object store unset (admins also see a hint from `GET /v1/admin/s3`). Local-only; no SaaS fallback.
- **No upload UI** here — chat/matter upload stays in Legal Assistant; general vault upload remains held.

## Assistant History (phase 5)

- Lists `GET /v1/conversations` (visible matters only); optional client filter by title/matter/model.
- Select a thread to preview `GET /v1/conversations/{id}/messages`.
- **Continue in Legal Assistant** sets `/?matter=…&convo=…` so home resumes that thread (existing plan-then-approve chat).
- No new backend; no vault upload; loopback `/v1` only.

## Workflows (phase 6)

- Lists `GET /v1/workflows` with name, enabled/disabled, and step count; client filter.
- Select a row for `GET /v1/workflows/{id}` detail (ordered steps: skill / tabular_review).
- **Run** uses `POST /v1/workflows/{id}/run` with `{ matter_id }` against an existing matter — disabled workflows and missing matter fail closed.
- Empty states when no workflows / no matters; no new backend, no vault upload, loopback `/v1` only.

## Review Tables (phase 7)

- Matter picker → `GET /v1/matters/{matter_id}/review-tables` (name + column count); client filter.
- Select a table for `GET /v1/review-tables/{id}` detail (columns + pivoted rows).
- **New table** uses `POST /v1/matters/{matter_id}/review-tables` with default Extract / Risk schema.
- **Run stub** → `POST /v1/review-tables/{id}/run`; **Export CSV** → `GET /v1/review-tables/{id}/export`.
- Empty states when no matters / no tables / no rows; existing `/v1` only; no AGPL paste; vault upload still held.

## Administration cards (phase 8)

- **Model Providers**, **Storage**, and **Knowledge** panes: collapsed cards show name + light status; pencil expands the existing inline editor; **New** opens the create form.
- Reuses `GET/POST/PATCH/DELETE /v1/admin/providers` (+ `/test`, `/{id}/discover`), `GET/PUT /v1/admin/s3` (+ `/test`), `GET/PUT /v1/admin/vector` (+ `/test`). Test/Discover remain fail-closed allowlist on the API.
- Security egress Admin not changed this phase (fail-closed `assert_allowed` remains). No AGPL; vault upload still held.

## Profile / password (phase 9)

- Profile pane: editable display name via `PATCH /v1/auth/me`.
- Change password via `POST /v1/auth/password` (current + new); local auth only; other sessions cleared.
- Agents / Skills / Settings shortcuts remain on the profile surface. No OIDC/IdP.

## Users / Groups (phase 10)

- Replace read-only Users/Groups with create/edit against existing `GET/POST /v1/users`, `PUT /v1/users/{id}/roles`, `GET /v1/roles`, `GET/POST /v1/groups`, and group member add/remove.
- New user default role is `lawyer` (from `/v1/roles` only — no invented privileged roles).
- Business Unit and AI Tokens: disabled TBD placeholders (no backend).
- Security Admin / egress toggles not added; leave fail-closed allowlist alone.

## Users / RBAC (phase 10)

- Users/Groups admin pane: create user (email, display name, password, roles defaulting to **lawyer**), edit roles, create groups, add/remove members via `/v1/users`, `/v1/users/{id}/roles`, `/v1/groups`, membership routes.
- Do not elevate Lawyer by default. Business Unit / AI Tokens omitted (TBD). Security Admin egress untouched (fail-closed).

## Command Center (cc-3)

- Admin-only shell against local `/v1/admin/usage/summary` (window week|month|quarter; optional user_id/group_id/model_name). No egress analytics; chart cards deferred to later cuts.

Command Center (admin): Top Power Users and Active Users history from local `/v1/admin/usage/by-user` and `/v1/admin/usage/active-users` (display_name + ids; no email/prompt egress).

Command Center (admin): Matters managed/resolved + Files per Matter from local /v1/admin/usage/matters-overview, /files-per-matter, /by-matter (titles/ids only; no vault bytes).

Command Center (cc-6): `app_admin`-only role gate (URL bounce + API 403); local CSV via `GET /v1/admin/usage/export.csv` (browser download, no phone-home).
