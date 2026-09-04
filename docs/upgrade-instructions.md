# Upgrade instructions (for coding agents)

Read this file **end to end** before editing code. Then execute **one phase per branch/PR**. Do not start phase N+1 until phase N definition of done passes. If a check fails, stop and report the failing check plus the files you touched.

This document turns Donna from a Harvey-shaped control plane (nav labels + FastAPI glue) into a matter-native legal work engine. It is an execution spec, not product marketing.

Audience: Grok Bot, Grok Build, Claude Code, Cursor, or this repo's connected Grok.

---

## 0. Operating rules

1. One phase per PR. Branch name `up-N-short-slug` (example: `up-1-langgraph-harness`).
2. Prefer small diffs that compile. Do not drive-by reformat, rename, or "improve" unrelated files.
3. Keep Python backend + TypeScript Next.js UI. Do **not** rewrite the stack in Go, Rust, Java, Electron, or a second backend language.
4. Keep Apache-2.0. Attribute any MIT/Apache code you adapt. **Never paste AGPL** (especially `Open-Legal-Products/mike`).
5. Fail-closed stays fail-closed. No silent cloud fallback. No public OpenAI default.
6. Do not enable `bash`, browser-use, Graph, generic HTTP, or MCP in phases 1–6.
7. Do not train or fine-tune a legal model. Route task classes across existing local endpoints.
8. Do not add nav cards or admin screens until phases 1–6 work.
9. Do not Kubernetes-first. Compose on the workstation stays the default. PCAI remap is later.
10. After each phase: update this file's **Progress** table (check the phase) and add/adjust tests under `apps/api/tests/`.

### Progress

| Phase | Status |
|------|--------|
| 1 LangGraph harness + tool loop | not started |
| 2 Review Tables unstub | not started |
| 3 Challenger + parallel + stream | not started |
| 4 Matter UI kit + freeze `apps/web` | not started |
| 5 Playbooks + OOXML redline | not started |
| 6 Memory + Libraries RAG + Word graphs | not started |
| 7 Admin-gated connectors | not started |
| 8 Eval harness | not started |

---

## 1. Goal

A lawyer can open a **matter**, approve a **plan**, watch specialists work, and download:

- a cited `.docx` (tracked changes when the task is review/redline)
- an honest review-table `.xlsx` (every cell quoted or explicitly `not found`)

without the product being a chat box that happens to have a vault behind it.

Local-first: Ollama/vLLM now, MLIS later. MinIO now, X10000 later. Qdrant now, PCAI Qdrant later.

---

## 2. Hard constraints

### Keep (do not rip out)

| Piece | Path / note |
|------|-------------|
| FastAPI control plane | `apps/api/donna_api/` |
| ARQ worker | `apps/worker`, `apps/api/donna_api/arq_worker.py`, `jobs.py` |
| Postgres + Alembic | `apps/api/alembic/` |
| Redis | Compose / config |
| MinIO / S3 adapter | `apps/api/donna_api/s3store.py` |
| Qdrant + FTS + pgvector plugin | `apps/api/donna_api/retrieval/` |
| Docling ingest path | `apps/api/donna_api/ingest/` |
| LiteLLM-class local gateway | `packages/shared-py` / `donna_shared.gateway` — fail-closed |
| Matter vault + citation pin schema | `citations.py`, file span endpoints |
| SKILL.md catalog | `skills/*/SKILL.md`, `packages/skills` |
| Closed-tool sandbox policy | `packages/harness/donna_harness/policy.py` |
| Human plan-approve / promote-approve | Legal Assistant UI + journal |
| Next.js App Router UI | `apps/web-next` |
| Word add-in path | `apps/office`, `apps/word-addin` — wire in phase 6, do not delete |
| Helm / Compose / PCAI recipes | `deploy/`, `docs/install-pcai.md` |
| Local auth | no OIDC rewrite in this upgrade |
| Apache-2.0 | do not paste AGPL |

### Rewrite (this is the upgrade)

| Piece | Why |
|------|-----|
| `packages/harness` | Keyword planner, not a runtime |
| `apps/api/donna_api/orchestrate.py` | One-shot specialist scripts |
| Review table runner | Stubbed |
| Playbook executor | `nda.yaml` is three labels |
| Citation path | Pins stored, quotes not verified |
| UI kit + matter IA | Admin chrome, no design system |
| Skill library | Four primitives |
| Deliverables | `deliverable.md` instead of docx/xlsx |

### Do not do

- Copy code from `Open-Legal-Products/mike` (AGPL-3.0).
- Fork Open WebUI or make Donna look like a generic chatbot theme.
- Vendor Eigent's Electron desktop or lock the server to CAMEL.
- Enable `bash` / browser / MCP by default on privileged matters.
- Train Tenet-class weights on the workstation GPU.
- Add 500 agents. Ship about 12 that finish work.
- Change object storage, vector DB, or model-provider abstractions except to consume them better.

---

## 3. Smoking guns (read these first)

Read in this order before phase 1:

1. `docs/architecture.md`
2. `docs/api-surfaces.md`
3. `packages/harness/donna_harness/plan.py` — keyword heuristics (`review` / `draft` / `research`) + optional LLM JSON of a linear worker list. Four types only: retriever, reviewer, drafter, researcher.
4. `packages/harness/donna_harness/policy.py` — `CLOSED_TOOLS` / `FORBIDDEN_TOOLS`. Keep this gate.
5. `apps/api/donna_api/orchestrate.py` — specialists do 1–2 sandbox calls then one `complete_chat`. No tool loop, no replan, no critic, no parallel merge.
6. `apps/api/donna_api/review_tables.py` — `run_review_stub` writes cells like `(stub) {label} · {filename}`.
7. `apps/api/donna_api/routers/review.py` — `POST /review-tables/{id}/run` returns stub mode.
8. `apps/api/donna_api/routers/reviews.py` — `POST /reviews/{id}/run` uses `_run_cell` → `run_specialist(reviewer)` one-shot, no quote verify.
9. `apps/api/donna_api/playbook_defs/nda.yaml` — three labels, not a playbook.
10. `apps/web-next/package.json` — depends on **only** `next`, `react`, `react-dom`.
11. `apps/web-next/lib/legal-assistant.tsx`, `panes.tsx`, `review-tables.tsx`, `stream.ts`.
12. `apps/web/` — legacy Python UI. Freeze in phase 4; do not feature it.

Also note from `docs/api-surfaces.md`:

- Libraries items ship with `rag_indexed` always false in the current cut.
- Workforce mode is a named journal pipeline, not a runtime.
- Connectors stay refused until phase 7.

---

## 4. Target runtime (phase 1 contract)

Add **LangGraph (MIT)** as the durable agent runtime **inside** `packages/harness`. Checkpointer = existing Postgres (LangGraph Postgres checkpointer or equivalent table). ARQ remains the job runner for long fan-out (review tables).

Graphs to introduce (names are normative):

| Graph | Role |
|------|------|
| `assistant` | Matter-scoped ReAct tool loop. Lawyer talks only to Counsel / Chief of Staff. |
| `playbook` | Deterministic DAG + `interrupt()` at human gates (reuse Approve & run). |
| `workforce` | Coordinator + parallel workers + merge. Opt-in; default remains single-agent. |
| `review_table` | Each cell is a sub-run; fan-out via ARQ. |
| `redline` | Produce OOXML tracked changes into a `.docx`. |

### Closed tools (phases 1–6)

Keep existing:

`vault_search`, `read_file`, `list_files`, `grep_files`, `write_output`, `edit_output`, `cite`

Add when the phase needs them (still closed, still sandboxed):

`glob_files`, `extract_field`, `verify_span`, `redline_docx`

Do **not** add to `CLOSED_TOOLS` in phases 1–6: `web_search`, `fetch_url`, `bash`, `bash_sandbox`, `graph`, `mcp`, `http`.

`verify_span` rule: a citation may enter a deliverable only if the quoted text exists in the retrieved chunk (exact or normalized whitespace). Otherwise the cell/claim must be `not found` or stay unpublished.

### Workers (add across phases 1–5; do not invent 50)

- Counsel / Chief of Staff (only user-facing agent)
- Retriever
- Reviewer
- Assumption challenger (phase 3 — required)
- Drafter
- Redliner (phase 5)
- Tabular extractor (phase 2)
- Librarian (phase 6)

Each worker: own system prompt, own tool allowlist, own model route (cheap local for retrieve/extract; stronger route for counsel/draft). User never chats a worker directly.

### Matter context pack (inject every turn)

Matter meta, parties, jurisdiction, file list / selected docs, prior run ids, standing instructions (empty until phase 6), active playbook / review table id, ethical-wall scope.

Journal/runs remain the audit spine. Graph state must be recoverable after process restart (needed later on PCAI).

---

## 5. License allow / deny

| Source | License | What you may do |
|--------|---------|-----------------|
| langchain-ai/langgraph | MIT | Depend on it. Use interrupts + checkpointer. |
| eigent-ai/eigent | Apache-2.0 | Steal workforce UX patterns (Space/Session/Task, plan cards, worker timeline). Do **not** vendor Electron or CAMEL as the server. |
| harveyai/harvey-labs | MIT | Eval tasks / rubric in phase 8. |
| sure-scale/doc-haus | MIT | Patterns: reviewer → challenger → summarizer, OOXML redlines, matter-as-workspace. Do not swallow OpenCode as a second runtime unless a later human explicitly accepts Bun. |
| LegalQuants/lq-ai, lq-skills | Apache-2.0 | Citation-verifier *mechanism* and SKILL.md ideas. Do not take an Open WebUI-fork UI. |
| ThomasMoreAI/legal-skills-open and other **Apache-2.0 / MIT** SKILL.md packs | as marked | Rewrite as Donna-native skills. Do not vendor foreign product names. |
| CUAD / MAUD schemas | research | Field lists for playbooks / review columns. |
| python-docx, openpyxl, python-pptx, Docling | already in tree / optional | Artifacts + ingest. |
| Open-Legal-Products/mike | **AGPL-3.0** | Product nouns only. **No code, no clean-room paste from their source.** |
| OpenContracts, AiWorkdeck | AGPL | Do not copy. |

If a file you want to copy is not clearly MIT or Apache-2.0, stop and ask.

---

## 6. Phases

### Phase 1 — LangGraph harness + tool-loop Assistant

**Files to touch**

- `packages/harness/` (replace heuristic `plan.py` as the *runtime*; keep `policy.py` as the gate)
- `packages/harness/README.md`
- `apps/api/donna_api/orchestrate.py` (delegate to harness graphs; delete one-shot specialist scripts)
- `apps/api/donna_api/routers/chat.py`, `routers/runs.py`, `journal.py` as needed for thread ids / interrupts
- `apps/api/requirements.txt` — add pinned `langgraph` + required checkpoint extra
- `apps/api/tests/` — loop + interrupt + forbidden-tool tests
- Alembic only if you add checkpoint / run-state tables

**Contract**

- Counsel plans with tools, not keyword substrings.
- A single user message can cause multiple tool calls until the model stops or hits a human interrupt.
- Plan-approve remains: graph pauses with `interrupt()` (or equivalent) before side-effecting writes when the existing UI would have shown Approve & run.
- Forbidden tools still raise `ToolDenied` and are never added to a plan.
- Default path is single-agent. Workforce flag stays opt-in and may still be a thin wrapper until phase 3.

**Done when**

- [ ] `plan_turn()` keyword heuristic is no longer the production planner.
- [ ] Uploading 1–2 matter files and asking "what is the liability cap?" yields an answer with at least one citation pin that opens `/v1/files/{id}/span`.
- [ ] Asking to write a memo creates an artifact under matter outputs via `write_output` / `edit_output`, not only a chat bubble.
- [ ] Tests prove `web_search` / `bash` remain denied.
- [ ] Process restart can resume an interrupted plan-approve run.

**Stop if** you need bash, MCP, or a new UI framework to make the loop work. You do not.

---

### Phase 2 — Review Tables actually run

**Files to touch**

- `apps/api/donna_api/review_tables.py` — delete `run_review_stub`
- `apps/api/donna_api/routers/review.py`
- `apps/api/donna_api/routers/reviews.py` — unify with the real runner; do not leave two semantics
- `apps/web-next/lib/review-tables.tsx`
- New skill `skills/extract_field/SKILL.md` + tool impl
- Tests with a fixture PDF/DOCX and a known phrase

**Contract**

Each cell:

1. retrieve candidate spans from **that file only**
2. extract the answer
3. attach `{file_id, locator, quote, char_span}`
4. `verify_span` — fail closed to `not found` if the quote is not in the chunk
5. lawyer can later comment / override (schema may already exist; wire it if present)
6. `GET .../export` returns real XLSX via `openpyxl` (already a dependency)

Columns = questions. Rows = documents.

**Done when**

- [ ] No response body or DB cell contains the substring `(stub)`.
- [ ] Export XLSX opens in Excel/LibreOffice with one row per file and quoted answers or `not found`.
- [ ] A unit test plants a sentence in a fixture and recovers it in the matching column.
- [ ] Both review routers call the same runner.

**Stop if** you start building related-doc grouping, privilege detection, or a new grid product before the stub is gone.

---

### Phase 3 — Challenger, parallel workers, streaming traces

**Files to touch**

- `packages/harness` workforce graph
- `apps/api/donna_api/orchestrate.py` / jobs
- `apps/web-next/lib/stream.ts`, `legal-assistant.tsx`
- Optional worker cards in existing chrome (no design-system rewrite yet)

**Contract**

- Independent retrieve/review steps run in parallel when the plan says so.
- Assumption challenger attacks the draft findings; only claims that survive go to the user.
- SSE/journal already used by chat must emit tool/worker events the UI can render (worker id, tool name, status). Do not log prompts or vault bytes.
- Workforce remains opt-in (`workforce=true` / UI chip).

**Done when**

- [ ] A Team/Workforce run shows at least two specialists with distinct journal steps and a merge.
- [ ] Challenger can drop or flag an unsupported claim.
- [ ] UI shows a live plan / worker timeline, not only a final markdown blob.

**Stop if** you take this as a reason to import CAMEL or Electron.

---

### Phase 4 — Matter workspace UI

**Files to touch**

- `apps/web-next/package.json` — add Tailwind + shadcn/Radix + `clsx`/`tailwind-merge` + `@tanstack/react-table`. Stay on Next 15 / React 19.
- `apps/web-next/lib/*` — split the 45KB/55KB blobs; do not keep growing them.
- `apps/web-next/app/` — matter-centric routes
- Freeze `apps/web` (README note: not served). Do not port features back to Python UI.

**Contract — information architecture**

Matter is the Space:

- Left: matters / recent
- Center: document viewer that citation pins jump into
- Assistant: plan card + worker timeline + artifact drawer
- Matter tabs: Docs · Assistant · Review · Artifacts · Runs

Do not add new top-level nav items.

**Done when**

- [ ] `package.json` is no longer next/react/react-dom only.
- [ ] Citation click opens the source span in a viewer.
- [ ] Artifacts list shows files (docx/xlsx), not only chat history.
- [ ] Compose still serves `apps/web-next` on loopback:3000. No `npm run dev` required for the default install path.

**Stop if** you fork Open WebUI or rebuild the app as a desktop shell.

---

### Phase 5 — Playbooks + OOXML redline

**Files to touch**

- `apps/api/donna_api/playbook_defs/` — replace outline-only `nda.yaml`; add `msa.yaml`, `dpa.yaml`
- `apps/api/donna_api/playbooks.py`
- New skill `skills/redline_docx/SKILL.md` + implementation using `python-docx` (already in `apps/api/requirements.txt`)
- `redline` graph in the harness
- Tests with a short NDA fixture

**Playbook YAML contract** (normative fields)

```yaml
id: nda
issues:
  - id: liability_cap
    question: "What is the liability cap?"
    firm_position: "Cap at 12 months fees"
    fallback: "Cap at 12 months fees; exclude IP + confidentiality + data breach"
    severity: high
    extract: { type: money_or_text }
    redline: { action: replace_or_comment }
outputs:
  - memo_docx
  - redline_docx
```

Pipeline: retrieve → classify vs playbook → redline → compile counsel memo. Human gate before publish.

**Done when**

- [ ] NDA playbook run produces a `.docx` memo **and** a tracked-change `.docx`.
- [ ] Opening the redline in Word/LibreOffice shows revisions, not a plain rewrite pasted as a chat answer.
- [ ] `nda.yaml` is no longer three step labels.

**Stop if** you implement 20 practice areas. Three playbooks is the phase.

---

### Phase 6 — Memory, Libraries RAG, Word on the same graphs

**Files to touch**

- New small Memory store (user + matter standing instructions). Not model training. No prompts in Command Center exports.
- `apps/api/donna_api/promote.py`, libraries routers — `rag_indexed` may become true **only after** human approve
- `apps/office`, `apps/word-addin`, `docs/word-addin.md` — pane calls the same graphs as Legal Assistant (plan, cite insert, redline)
- Librarian worker

**Done when**

- [ ] Standing instructions (citation style / memo headings) affect the next Assistant turn without being re-pasted.
- [ ] Approved Library item can be retrieved when Library is On; unapproved items cannot.
- [ ] Word pane can insert a cited paragraph or apply a redline produced by the harness.
- [ ] Rejected promote still never indexes.

**Stop if** you build Outlook, mobile, or DMS sync here.

---

### Phase 7 — Admin-gated connectors

**Files to touch**

- `packages/connectors`
- `packages/harness/donna_harness/policy.py` — still fail-closed; allowlist per instance config
- Admin Model/Security cards only as needed
- Optional: CourtListener, AustLII, legislation.gov.au as explicit enabled skills

**Contract**

Default remains off. Admin enables a named connector. Egress allowlist is asserted **after** loopback rewrite, same as today's gateway.

**Done when**

- [ ] Fresh install still cannot call the public web.
- [ ] Enabling one connector in Admin makes that tool available to Counsel; disabling removes it without a restart race.

**Stop if** you enable everything because "the user said online is allowed." Allowed means gated, not on.

---

### Phase 8 — Eval harness

**Files to touch**

- `eval/` at repo root (new) or `apps/api/tests/eval/`
- Model-route score table written locally (no phone-home)

**Contract**

Use public / MIT eval material (Harvey Labs-style tasks, CUAD-like extraction). Score extract vs reason vs draft routes separately.

**Done when**

- [ ] `python -m ...` (or documented pytest marker) runs a fixture suite against the configured local endpoint.
- [ ] A failing citation-verify case is part of the suite.

---

## 7. Product definition of done (after phase 6)

A reviewer who never saw this repo should be able to:

1. Install via Compose (`docs/install-docker.md`) and open `http://127.0.0.1:3000`.
2. Create a matter, upload two contracts.
3. Ask a question and click a citation into the file span.
4. Run a review table and export XLSX with no `(stub)` cells.
5. Approve an NDA playbook and download a tracked-change DOCX.
6. Confirm Admin → egress still fail-closed on a fresh instance.

If those six work, Donna is no longer "a basic WebUI + Python glue." If they do not, do not start Command Center polish, Horizon Scanning clones, or Kubernetes work.

---

## 8. PCAI later (out of scope for this upgrade)

When the six checks above pass on the workstation:

- Models: Ollama / vLLM → MLIS (`inference.base_url` only)
- Vectors: local Qdrant → PCAI Qdrant
- Objects: MinIO → X10000
- API + web + workers: Compose → Helm (`docs/install-pcai.md`)

Do not redesign the app around PCAI. The adapters already exist so the app does not care.

---

## 9. Starter prompt (paste into the coding agent)

```text
You are upgrading maubhpe/Donna-Grok.
Read docs/upgrade-instructions.md end to end.
Execute only the first phase whose Progress row is "not started".
Follow Operating rules. Do not copy AGPL. Do not enable bash/MCP.
Open a branch named up-N-short-slug, implement that phase, add tests,
update the Progress table, and stop for review.
```
