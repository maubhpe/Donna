# API surfaces (developers)

Human install and product overview live in the root [README](../README.md). This page keeps `/v1` endpoint notes that used to clutter the main README. It is not a full OpenAPI dump.

## Auth / profile

- `POST /v1/auth/password` — change password; revokes other Session rows and keeps the current cookie session.
- `PATCH /v1/auth/me` — editable display name (email shown in Profile).
- Local auth only in this cut (no OIDC/IdP).

## Users / groups (admin)

- `GET`/`POST`/`PATCH` `/v1/users`, `/v1/groups`, `/v1/roles`.
- Default role Lawyer; fail-closed egress; no Lawyer elevation by default.
- Business Unit / AI Tokens UI placeholders remain TBD.

## Matters / vault / conversations

- `GET`/`POST` `/v1/matters` — list/create (title + client).
- Matter vault files under `/v1/matters/{id}/files`; content/download via `/v1/files/{id}/…`.
- `GET /v1/conversations` — Assistant History (filter + message preview).


## Vault ingest + matter RAG (cw-2)

- `POST /v1/matters/{id}/files` — upload to matter vault; chunks via **Docling when installed locally**, else legacy pypdf/docx/xlsx/pptx/utf-8. Response includes `ingest_engine`, `chunk_count`. Bytes stay local (object store + Postgres chunks; optional Qdrant upsert when vector+embed configured). No cloud OCR.
- `GET /v1/ingest/status` — reports whether Docling is importable; auth required; no network probe.
- `POST /v1/matters/{id}/retrieve` — matter-scoped hybrid FTS (+ Qdrant when configured); citation pin fields enriched from Postgres.
- Legal Assistant shows citation pins from chat SSE `citations` events and conversation history; pin click loads `/v1/files/{id}/span` (Postgres only).


## Inference gateway (cw-3)

- LiteLLM-**class** local routing in `donna_shared.gateway` (not a vendored LiteLLM binary): task-class routes over configured `inference.base_url` only — no public OpenAI default / no phone-home.
- Empty or misconfigured provider stays **fail-closed** (`InferenceNotConfigured` / `EgressDenied`). Destinations are `assert_allowed` **after** Docker loopback rewrite.
- Run journal steps expose `model_id` + `route_id` (ids only; no prompts/secrets) on `GET /v1/journal/runs/{id}` and matter run lists.

## Workflows

- `GET /v1/workflows`, `GET /v1/workflows/{id}`, `POST /v1/workflows/{id}/run`.
- Fail closed when disabled or missing matter.

## Review Tables

- List: `GET /v1/matters/{id}/review-tables`
- Detail: `GET /v1/review-tables/{id}`
- Create: `POST /v1/matters/{id}/review-tables` (default Extract/Risk schema)
- Run: `POST /v1/review-tables/{id}/run` (per-cell extract + `verify_span`; `mode=extract`)
- Cell override: `PATCH /v1/review-tables/{id}/rows/{row_id}` (audited; clears pin)
- Export: `GET /v1/review-tables/{id}/export?format=csv|xlsx`
- Empty matters yield zero rows (no fabricated documents / no stub cells).

## Command Center (app_admin)

- Gate: `app_admin` only (UI bounce + API 403).
- Chat/orchestrate writes local Postgres `usage_events` (model id, tokens in/out, user/group/BU nullable, matter_id — no prompts, completions, vault bytes, or secrets).
- Aggregates: `GET /v1/admin/usage/*` with windows `week` | `month` | `quarter`
  - summary, by-user, by-group, by-model, by-business-unit, active-users
  - matters-overview, files-per-matter, by-matter (titles/ids only)
- CSV: `GET /v1/admin/usage/export.csv` (browser download; no phone-home / no egress analytics SDK).

## Admin cards

- Model Providers, Storage, Knowledge — Test/Discover on existing fail-closed allowlisted `/v1/admin/*` endpoints.
- Security egress Admin left fail-closed.


## Workforce mode (cw-6)

- Opt-in only (`workforce=true` / Legal Assistant **Workforce** chip). Default remains single-agent; never silently enabled.
- `POST /v1/matters/{id}/runs` with `{propose:true, workforce:true}` creates a planned journal run with specialist job-title steps (Coordinate → Ingest → Research → Draft → Review → Playbook). Mid-run **Review** gate keeps plan-approve gates.
- `workforce=false` / omitted → existing demo propose path (Research → Review → Draft).
- Playbook start may tag `workforce_mode` but keeps the playbook step graph; promote/vault upload unchanged.
- Responses expose `workforce_mode` on journal run JSON (ids + titles only; no prompts/secrets). No Electron, no cloud, no AGPL deps.

## Libraries + promote (cw-5 / Phase 6 RAG)

- `GET /v1/libraries/collections` — org shelves (legislation / forms / precedents); seeded on first visit.
- `GET /v1/libraries/items` — published firm-library entries (`rag_indexed` true after human Approve indexes chunks).
- `GET /v1/libraries/proposals?matter_id=` — promote proposal journal (ids/status + scrub preview; no secrets).
- `POST /v1/matters/{id}/promote` — lawyer proposes (file / knowledge / output); creates `proposed` only.
- `GET /v1/promote/{id}` — scrub preview for human review.
- `POST /v1/promote/{id}/approve` — human Approve → lands `LibraryItem`, chunks + FTS index (`rag_indexed=true`); vectors best-effort when embed configured.
- `POST /v1/promote/{id}/reject` | `/cancel` — fail-closed; no Library write.
- Chat/Assistant `library_on=true` merges firm-library hits into `vault_search` / hybrid retrieve; `library_on=false` (default) is vault-only.
- No vault upload / cloud DMS / new egress in this surface.

## Memory (Phase 6)

- `GET /v1/memory?matter_id=` — standing instructions visible to actor (user + matter + org).
- `POST /v1/memory` — create (`scope`: user | matter | org); org scope requires lawyer+.
- `PATCH /v1/memory/{id}` | `DELETE /v1/memory/{id}` — manage own/matter/org (gated).
- Injected into Assistant / synthesize system pack on every run (not training).

## Word pane graphs (Phase 6)

- `POST /v1/office/assist` — same Assistant/playbook/redline graphs with **required** `document_text` (open Word doc). Returns insertable text + verified citation pins. Not a bare `/chat` wrap.
- Existing `POST /v1/office/insert` | `/cite` — insert prior outputs/answers/pins.

## Quick health check

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```
