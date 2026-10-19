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
- Matter vault files under `/v1/matters/{id}/files`; content/download/bytes via `/v1/files/{id}/…` (`/bytes` = raw session-auth bytes for Preview).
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

- `GET /v1/workflows`, `GET /v1/workflows/{id}`, create/update (graph + steps), `DELETE /v1/workflows/{id}`, `POST /v1/workflows/{id}/run`.
- Graph nodes may carry closed-tool and skill **binds** per stage (`tools` / `skills`); forbidden/restricted tools are dropped on save. Run results record those binds (full per-tool stage invoke still a later cut).
- Each stage may carry ad-hoc **`instructions`** (text, trimmed, max 4000 chars), saved with the graph node and its derived step. A run feeds them to that stage: every stage result carries `instructions`. A Review stage with no column schema but with instructions runs as a review table whose one column question is the instructions (API run and background worker; steps saved earlier as record-only are upgraded at run time); with neither, it stays record-only. Since 0.5.5, Research, Draft and Produce run on the configured local model through the closed-tool loop (`donna_api.workflow_stages`, shared by API and worker) with the instructions as the User's added instruction plus the stage's bound tools/skills; Research reads Matter Files and the run's `library_keys` (optional on the run body), web tools only when Admin enabled them; Draft/Produce write Matter Outputs only; no model → the stage fails in plain words. The run response adds `reply` (plain-language line per stage; the Workflows screen **Run** and the Legal Assistant **Workflow** chip both render it with download chips for each stage's `outputs`, never the run id). Ingest stays record-only. 0.5.5 T1b: Research is read-only — write tools (`write_output`, `edit_output`, `produce_office`, `fill_pdf_form`) bound on a Research stage are never offered and are refused if called (`read_only_refused`); only Draft/Produce save Matter Outputs. Model stage rows add `tool_calls` and `library_keys`; Draft/Produce with no file add `no_file_reason` (`no_tools` / `not_tried` / `refused` / `failed`), and the reply says why in plain words; Research with no reads says it answered without searching or found nothing. A stage that fails partway keeps `status: failed` with `error` and still lists the files it already saved in `outputs` (reply: "stopped partway … Saved to Matter Outputs before it stopped: …"). Run body `background: true` (default false) queues the run for the worker instead (`run.status: queued`, empty `results`); the queued run carries `actor_id` and `library_keys` (`donna_api.jobs.queue_workflow_run`), so background Research reads the chosen Libraries as well as the Matter Files. 0.5.6: the `reply` heading says "completed" only when every stage did what was asked, otherwise "finished with problems": a stage that did not finish, a refused picked Skill (any stage, Ingest included, API and worker), a picked Tool that was off, a "Couldn't …" line (refused / failed call, web off), a Research line that only listed files ("Listed N Matter Files but didn't search them"), or a Draft/Produce "No file was saved …" line. Each result row carries `problem` (bool, from the same code that writes its line); the API run response adds `run.problems` and the worker result adds `problems` (bool); the stored run `status` is unchanged. Model stage rows add `tool_runs` (`tool`, `ok`, and Matter/Library file counts for a listing; a quote that found no real Matter File passage, live Matter File or firm Library item is `ok: false, unresolved: true` and is not counted as a read — the line says "Couldn't quote a source: the passage wasn't found in the Matter Files."); the Research line says it searched or read only when such a call succeeded, otherwise what it did (e.g. "Listed 4 Matter Files but didn't search them") and each refused or failed call (e.g. "Couldn't search: web access is off.").
- `DELETE /v1/workflows/{id}` (lawyer, same org) removes the workflow and its run records first (FK-safe, `deletes.purge_workflow`); Review Tables a run created, Matter Files and Outputs stay. 404 when missing or another org's.
- The Legal Assistant **Workflow** chip inserts a start prompt; on Send the web client calls `POST /v1/workflows/{id}/run` for the open matter (not a chat turn).
- Fail closed when disabled or missing matter.

## Review Tables

- List: `GET /v1/matters/{id}/review-tables`
- Detail: `GET /v1/review-tables/{id}`
- Create: `POST /v1/matters/{id}/review-tables` — `{ name, schema? }`; empty schema → default Extract / Risk / Library Compare columns (Library Compare: ad-hoc instruction, no Skill).
- Edit: `PATCH /v1/review-tables/{id}` — `{ name?, schema? }`. Each column: `key`, `label`, `prompt`, optional `skill_id`, and Library choice `library_mode` (`none` default | `all` | `some`) + `library_keys` (Library collection keys, used only with `some`). Unknown or missing → `none`.
- Run: `POST /v1/review-tables/{id}/run` — `{ matter_file_ids }` (Matter-primary: 1 source row per Matter File; local extract). A column with no Library gives a cited extract; a column with Libraries (All = every firm Library, Some = the chosen keys, org-scoped) checks the Matter File against them → agree/challenge/negate with a verified quote + place on each side. Matter place is the chunk that holds the quote (file name only if none). Legacy `library_compare_by_file` is accepted and ignored; old stored per-file compare rows are hidden on read (not migrated). Legacy `primary_file_id` / `file_ids` still accepted as Matter File selection (correlate enrich retired).
- Library columns run on the model: the column instruction plus the chosen Library text (bounded: Matter File ≤12k chars, Library ≤12k chars over the 8 best-matching docs) go to the local `review` model (a reviewer Worker Agent's model if set, else `inference.routes.review` / default model; egress-gated, no cloud fallback). Every quote is checked against its own source (Matter File and Library doc), and a finding is kept only when both its Matter quote and its Library quote are found; a finding with either side unmatched is dropped and no place is invented. If nothing survives, the cell is `not found` with a plain note. The model's own explanation sentence is not shown or stored; a cell shows only the verdict and the two checked quotes with their places. With no model configured (or the call fails) the cell falls back to shared-wording matching under the same both-sides rule and says so in plain words. Library place shows the page (PDF) or slide when the stored Library file has one (re-read at run time; no migration); text-only shelf items show shelf · file name. Extract / Risk columns stay deterministic (no model).
- Delete: `DELETE /v1/review-tables/{id}` — editors on the Matter; removes the table and its rows/cells (FK-safe); Matter Files, Libraries and Matter Outputs are untouched. 404 after.
- Export: `GET /v1/review-tables/{id}/export` — download `.xlsx` anytime and persist to Matter Outputs (`X-Donna-Output-Id`); no cite-complete gate.
- Existing `/v1` only; no extraction rewrite in REFOCUS copy cuts.

## Skill import licence (app_admin)

- `POST /v1/skills/import` checks each Skill's licence (front matter `license`/`licence`, else pack manifest). MIT / Apache-2.0 / BSD (2-Clause, 3-Clause, 3-Clause-Clear, 0BSD) / Boost (`BSL-1.0`) pass; AGPL always refused; GPL, LGPL changed or copied, MPL, EPL, SSPL-class (incl. `BUSL-1.1` Business Source — not Boost), BSD-4-Clause, Elastic, Commons Clause, proprietary, other or missing licences are refused until approved. Unchanged LGPL used as a separate dependency passes when front matter or pack manifest says `license_modified: false` (absent = treated as changed).
- Approval: one exact entry `"<skill id>|<licence>|<license_modified>"` (licence = normalised SPDX expression, `NOASSERTION` if missing; license_modified = `true` / `false` / `unset`; matched case-insensitively) in `skills.licence_approvals` — either the Admin settings row via `PUT /v1/admin/settings` `{"values": {"skills.licence_approvals": "[\"my-skill|GPL-3.0-only|unset\"]"}}` (JSON list or comma text) or `donna.yaml` `skills.licence_approvals`; the two are combined. A changed Skill id, licence or license_modified needs approval again. Bare Skill-id entries (old format) approve nothing; an Admin refused while one is listed is told to replace it. Refusals return 400: Admins see the licence and the exact entry to add; other users see plain words only. Each refusal is audited.

## Command Center (app_admin)

- Gate: `app_admin` only (UI bounce + API 403).
- Chat/orchestrate writes local Postgres `usage_events` (model id, tokens in/out, user/group/BU nullable, matter_id — no prompts, completions, vault bytes, or secrets).
- Aggregates: `GET /v1/admin/usage/*` with windows `week` | `month` | `quarter`
  - summary, by-user, by-group, by-model, by-business-unit, active-users
  - matters-overview, files-per-matter, by-matter (titles/ids only)
- CSV: `GET /v1/admin/usage/export.csv` (browser download; no phone-home / no egress analytics SDK).

## Admin Debug (app_admin)

- Gate: `app_admin` only. UI lives under **Administration → Debug** (not primary lawyer nav; not an LA composer chip).
- `GET /v1/admin/debug/runs` — recent org-scoped agent / journal / workflow runs (`failed=true` for errors). Donna DB rows only; no host disk dumps.
- `GET /v1/admin/debug/runs/{id}?source=agent|journal|workflow` — request / tools / components (secrets redacted).
- `GET /v1/admin/debug/functions` — local `/v1` paths behind each composer action, for cURL (current chip list: [product rules](internal/product-rules.md)). No public cloud URLs.
- Hardcoded LA function params persist in the admin browser (`donna.adminDebug.params`); Revert to Default restores code defaults.

## Admin cards

- Model Providers, Storage, Knowledge — Test/Discover on existing fail-closed allowlisted `/v1/admin/*` endpoints. `POST`/`PATCH /v1/admin/providers` persist display `name` (rename) and do **not** require chat/embed model ids; `GET /{id}/discover` registers every listed model.
- **Models (AM2 + AM4, app_admin):** `GET`/`PATCH /v1/admin/models` persist **model**-level enable flags per role (`assistant` any combo; `worker` and `embedder` at most one model). None enabled by default. Configured providers are treated as available for the role (no provider On/Off; `provider_enabled` PATCH is a no-op). Lawyer picker: `GET /v1/models/assistant` (auth; Assistant-enabled models only, labels `Provider Name - Model`). Local-only.
- Security egress Admin left fail-closed.


## Legal Assistant run posture (shipped)

- Lawyer talks **only** to Legal Assistant (product UI label). Runs are always **Single** — there is no Team / Workforce chip in the composer.
- Composer chips: see [product rules](internal/product-rules.md) (single source). Composer fill and preview actions may load vault bytes via `/v1/files/{id}/bytes` (and Library content) API routes, or invoke `inspect_pdf_form` / `fill_pdf_form` / `produce_office` through `POST /v1/tools/invoke`; persist only through Matter Outputs.
- Sequenced multi-step matter jobs belong in **Workflows** (visual canvas edit + run), not a recycled Team toggle.
- Send is approval (no plan-interrupt / Approve & run gate). Firm Library publish stays explicit Promote approve/reject.
- Legacy `workforce=true` journal APIs may still exist in the tree for older cuts — do **not** document or revive them as the lawyer-facing path.

## Libraries + promote (cw-5) + L3 upload/browse

- `GET /v1/libraries/collections` — org shelves (legislation / forms / precedents); seeded on first visit.
- `GET /v1/libraries/items` — published firm-library entries (`rag_indexed` always false in this cut — no silent firm RAG).
- `POST /v1/libraries/collections/{key}/files` — **L3** multipart direct upload (`upload` file + optional `title`); bytes go to the L1 Library object store (`s3.library_*`), never Matter vault. Shelf row is firm-only (`source_matter_id` / `source_file_id` null — L2).
- `GET /v1/libraries/collections/{key}/files` — **L3** browse files inside one Library (same rows as items filtered by collection).
- `GET /v1/libraries/items/{id}/content` — **L3** read Library store bytes (or body_text fallback); not Matter vault.
- `GET /v1/libraries/proposals?matter_id=` — promote proposal journal (ids/status + scrub preview; no secrets).
- `POST /v1/matters/{id}/promote` — lawyer proposes (file / knowledge / output); creates `proposed` only.
- `GET /v1/promote/{id}` — scrub preview for human review.
- `POST /v1/promote/{id}/approve` — **app_admin or matter owner** only → lands `LibraryItem`; never auto-indexes RAG.
- `POST /v1/promote/{id}/reject` | `/cancel` — fail-closed; no Library write.
- No Matter-vault upload / cloud DMS / new egress in this surface; Library uploads reuse existing MinIO via library prefix/bucket.

## Quick health check

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

## Closed tools (CONST-T2)

- `POST /v1/tools/invoke` — sandbox invoke for closed tools (for example `inspect_pdf_form`, `fill_pdf_form`, `render_pdf_page`, `ocr_document`, `run_sidecar`).
- Tool tiers, gating and write-lane policy: [architecture → Constitution tools (A / B)](architecture.md#constitution-tools-a--b).
