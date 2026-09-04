# Donna upgrade instructions (agent brief)

This file is the operating brief for upgrading Donna from a local-first **control plane with Harvey-shaped nav labels** into a local **legal work engine**.

Read this file end to end before editing code. Execute **one phase per branch/PR**. Do not start phase N+1 until phase N definition-of-done passes. If a check fails, stop and report: files changed, what failed, what you need.

Target repo: `maubhpe/Donna` (private, Apache-2.0). Default branch: `main`.

Companion docs:

- `README.md` — product surfaces and install
- `docs/architecture.md` — trust zones and process map
- `docs/product-ui.md` — operator UI notes
- `docs/api-surfaces.md` — HTTP surface
- `docs/configuration.md` — instance config
- `docs/install-pcai.md` — later remap, not this upgrade

---

## 0. Agent operating rules

1. Keep Python (API, worker, harness, ingest) and TypeScript/Next.js (web). Do not rewrite the language or move the control plane to Go, Rust, Electron, or an all-TS backend.
2. Keep fail-closed egress, matter-scoped sandbox, and human approval gates.
3. Do not paste AGPL source (especially Open-Legal-Products/mike). Study UX only.
4. Do not fork Open WebUI. Do not vendor Eigent’s Electron desktop or CAMEL as the server.
5. Do not enable `bash`, browser-use, Graph, MCP, `web_search`, or `fetch_url` by default.
6. Do not train a legal foundation model. Route task classes across configured local endpoints.
7. Do not add nav cards or new product nouns until phases 1–6 work.
8. Do not silently call public model hosts. Inference uses operator-configured `base_url` only.
9. Small diffs. Preserve Apache-2.0 headers. Attribute any MIT/Apache code you adapt.
10. Prefer adapters over rewrites: S3 interface, Qdrant interface, OpenAI-compatible LLM interface stay.

### How to work

```text
branch: upgrade/phase-N-<short-name>
commit messages: upgrade(phase-N): <what changed>
stop condition: phase DoD checklist all pass, or blocked with evidence
```

After each phase, update the “Phase status” table at the bottom of this file.

---

## 1. Goal

Make Donna feel like a local Harvey-class tool:

- Lawyer opens a **matter** (Space). Vault, parties, history, memory, playbooks are already bound.
- Lawyer describes work. Chief of Staff **plans**. Lawyer **edits/approves**.
- Specialists **loop on tools**, in parallel where independent, then merge.
- Every claim that survives into a deliverable has a **verified citation** (file + locator + quote span).
- Outputs are **artifacts**: `.docx` (citations + tracked changes), `.xlsx` review grids. Not `deliverable.md` in chat.
- Review Tables extract real answers per document, or return `not found`. Never `(stub)`.
- Same graphs serve Assistant, Review Tables, Playbooks, and the Word pane.

North-star test: a lawyer can upload an NDA pack, approve a plan, watch workers run, download a cited counsel memo and an honest review grid, and click a citation to the source span — on localhost, models from a local endpoint, objects in MinIO, vectors in Qdrant.

---

## 2. Non-goals (this upgrade)

- HPE PCAI production cutover (Helm already exists; remap later).
- Kubernetes-first on the workstation.
- Licensed Knowledge (Lexis, Westlaw, Practical Law).
- Harvey Tenet-class model training.
- Mobile app, Horizon Scanning, Everlaw MCP, Outlook add-in.
- 500 agent library. Ship ~12 excellent workers/playbooks.
- Enabling network tools “to make it smarter.”
- Rewriting `apps/web` (legacy Python UI). Freeze it. Do not invest in it.

PCAI remap later, no app rewrite:

| Today (beast) | Later (PCAI) |
|---|---|
| Ollama / local OpenAI-compatible | MLIS |
| local Qdrant | PCAI Qdrant |
| MinIO | X10000 |
| Compose | Helm / K8s |

---

## 3. Keep vs rewrite

### Keep (do not rip out)

| Area | Path | Why |
|---|---|---|
| FastAPI control plane | `apps/api/donna_api/` | Policy owner. UI never talks to models/S3/Qdrant. |
| ARQ worker | `apps/api/donna_api/arq_worker.py`, `apps/api/donna_api/jobs.py` | Durable background work |
| Postgres + Alembic | `apps/api/alembic/`, `apps/api/donna_api/models.py` | Metadata, runs, pins |
| Redis | Compose / config | Job queue |
| MinIO / S3 adapter | `apps/api/donna_api/s3store.py` | Maps to X10000 later |
| Qdrant + FTS + pgvector | `apps/api/donna_api/retrieval/` | Maps to PCAI Qdrant later |
| Docling ingest | `apps/api/donna_api/ingest/` | Document pipeline start |
| Fail-closed egress | `packages/shared-py`, `donna_api/policy.py`, `donna_harness/policy.py` | Legal privilege posture |
| Matter sandbox | `apps/api/donna_api/sandbox.py` | Closed tools only |
| SKILL.md catalog | `skills/*/SKILL.md`, `packages/skills/` | Legal IP layer |
| Plan approve / reject UI + API | Legal Assistant + `orchestrate.py` persist/approve | Harvey “lawyer shapes the plan” |
| Citation pin schema | `apps/api/donna_api/citations.py` | Extend with verifier; do not delete |
| Word pane path | `apps/office/`, `docs/word-addin.md` | Wire to graphs in phase 6 |
| Compose / Helm / PCAI docs | `deploy/`, `docs/install-*.md` | Deploy later |
| Next.js App Router | `apps/web-next/` | Right UI host; replace kit, not framework |
| Local auth | `apps/api/donna_api/routers/auth.py` | Stay local |

### Rewrite (this is the upgrade)

| Area | Current | Replace with |
|---|---|---|
| Planner | `packages/harness/donna_harness/plan.py` keyword heuristics | LangGraph graphs + tool loop |
| Specialists | `apps/api/donna_api/orchestrate.py` one-shot scripts | Real workers with multi-turn tools + critic |
| Review Tables | `run_review_stub` in `review_tables.py` | Per-cell extract + verify + XLSX |
| Playbooks | `playbook_defs/nda.yaml` three labels | Issues / positions / redline / memo schema + executor |
| Citations | pin struct only | pipeline stage: exact → tolerant → refuse if unverified |
| UI kit | Next+React only, giant TSX | Tailwind + shadcn/Radix, matter workspace |
| Dual UI | `apps/web` + `apps/web-next` | Freeze `apps/web`; one chrome |
| Skills | 4 primitives | Extract, redline, chronology, tabular, privilege later |
| Memory | absent | Standing instructions per user + matter |
| Libraries RAG | promote exists; index not live | Index on human approve |

---

## 4. Current smoking guns (verify before you start)

Read these first. They are the proof the surfaces are named, not built.

| File | What is wrong |
|---|---|
| `packages/harness/donna_harness/plan.py` | `plan_turn()` uses `_REVIEW` / `_DRAFT` / `_RESEARCH` token lists. Four types only: `retriever`, `reviewer`, `drafter`, `researcher`. |
| `packages/harness/donna_harness/policy.py` | Closed vs forbidden tools. **Keep this policy.** Extend closed tools carefully. |
| `packages/harness/README.md` | Documents the intended sandbox. Runtime does not match it. |
| `apps/api/donna_api/orchestrate.py` | `run_specialist()`: one `vault_search` / `list_files` / `write_output`, then one `complete_chat`. Researcher invokes `web_search` expecting denial. Drafter writes `deliverable.md`. |
| `apps/api/donna_api/review_tables.py` | `run_review_stub()` writes `f"(stub) {col['label']} · {rec.filename}"`. No model, no quote, no page pin. |
| `apps/api/donna_api/playbook_defs/nda.yaml` | Three steps (`research`, `review`, `draft`) with labels only. Not a playbook. |
| `apps/web-next/package.json` | Dependencies: `next`, `react`, `react-dom` only. No Tailwind, Radix, shadcn, table engine, markdown/cite renderer. |
| `apps/web-next/lib/legal-assistant.tsx` | ~45KB custom assistant chrome. |
| `apps/web-next/lib/panes.tsx` | ~55KB custom panes. |
| `apps/web-next/lib/review-tables.tsx` | UI over the stub runner. |
| `apps/web/` | Legacy Python UI. Freeze. Do not feature-add. |
| `skills/` | Enabled primitives: `read_matter_files`, `search_vault`, `cite_sources`, `write_deliverable`. Disabled: `web_search`, `fetch_url`, `bash_sandbox`. |

Also inspect:

- `apps/api/donna_api/sandbox.py` — tool invoke surface to wrap, not bypass
- `apps/api/donna_api/llm.py` — provider pair / fail-closed complete+stream
- `apps/api/donna_api/routers/chat.py` — Assistant HTTP; must emit plan + tool events
- `apps/api/donna_api/routers/review.py` and `routers/reviews.py` — review table API
- `apps/api/donna_api/playbooks.py` and `routers/playbooks.py`
- `apps/api/donna_api/promote.py` and `routers/libraries.py` — human-gated promote
- `apps/api/donna_api/citations.py`
- `apps/api/donna_api/docx_export.py`
- `apps/web-next/lib/stream.ts` — extend for tool/plan events
- `apps/web-next/lib/shell.tsx` — nav chrome

---

## 5. Target architecture

```text
Lawyer UI (Next.js matter workspace)
        |
        | HTTP / SSE
        v
FastAPI control plane  (auth, policy, egress allowlist)
        |
        +-- Postgres   matter, runs, tasks, pins, memory, checkpoints
        +-- Redis/ARQ  review-table fan-out, ingest, long runs
        +-- MinIO      blobs
        +-- Qdrant     embeddings
        |
        v
packages/harness (LangGraph)
        |
        +-- assistant graph     ReAct tool loop, matter-scoped
        +-- playbook graph      deterministic DAG + interrupt() gates
        +-- workforce graph     CoS + parallel workers + merge
        +-- review_table graph  one cell = sub-run
        +-- redline graph       OOXML tracked changes
        |
        v
Sandbox tools (network off unless admin-gated)
  list_files, read, grep, glob
  vault_search, cite, verify_span
  write_output, edit_output
  extract_field, redline_docx
  [optional later] web_search, fetch_url, MCP
        |
        v
Inference base_url from config only
```

Lawyer chats **only** with Chief of Staff. Workers never get a direct chat surface.

### Matter context pack (inject every turn)

Build a structured pack and put it in the system / state, not ad-hoc prompt soup:

- matter id, title, jurisdiction, practice area, parties
- file list (id, filename, bytes, ingest status)
- selected file ids if the UI scoped the turn
- prior run summaries + artifact paths
- standing instructions (Memory): user + matter + org
- active playbook key / review table id
- ethical-wall / ACL scope already enforced by the API

### Closed tool contract

Keep `donna_harness.policy` (`CLOSED_TOOLS` / `FORBIDDEN_TOOLS`) as the allowlist source of truth. Add `extract_field`, `verify_span`, `redline_docx`, and grep/glob aliases to **closed** tools as those phases land. Do **not** add `bash`, MCP, Graph, `web_search`, or `fetch_url` to `CLOSED_TOOLS` in phases 1–6.

Minimum closed tools after phase 1:

| Tool | Reads | Writes | Notes |
|---|---|---|---|
| `list_files` | matter snapshot | no | |
| `read_file` | one file / span | no | page-aware when ingest provides it |
| `grep_files` | snapshot | no | |
| `glob_files` | snapshot | no | |
| `vault_search` | Qdrant + FTS | no | return hits with file_id, locator, quote, score |
| `cite` | hits | no | formats `[n]` + pin payload |
| `verify_span` | file bytes + claimed quote | no | must prove quote exists |
| `write_output` | no | outputs/ only | never original vault files |
| `edit_output` | outputs/ | outputs/ | exact-string replace |
| `extract_field` | one file + column prompt | no | used by review tables |
| `redline_docx` | source docx + instructions | outputs/*.docx | tracked changes |

Forbidden unless a later phase explicitly flips an admin flag: `web_search`, `fetch_url`, `bash_sandbox`, Graph, MCP, generic HTTP.

---

## 6. License rules

Donna original code stays Apache-2.0. Do not paste AGPL.

| Source | License | Allowed use |
|---|---|---|
| langchain-ai/langgraph | MIT | Runtime, interrupts, Postgres checkpointer |
| eigent-ai/eigent | Apache-2.0 | Workforce **UX patterns**, Space/Session/Task nouns, React Flow for Agent Builder only. Not Electron. Not CAMEL-as-server. |
| harveyai/harvey-labs | MIT | Eval tasks + harness ideas. Do not put LAB private customer data anywhere. |
| LegalQuants/lq-ai, lq-skills | Apache-2.0 | Citation-verifier **mechanism**, SKILL.md playbook shape. Not their UI. |
| ThomasMoreAI/legal-skills-open and other Apache SKILL.md packs | Apache-2.0 where marked | Rewrite as Donna-native skills. Do not dump unmodified third-party branding. |
| sure-scale/doc-haus | MIT | Matter-as-workspace, challenger worker, OOXML redline **patterns**. Do not swallow a second agent runtime. |
| python-docx, openpyxl, Docling | existing family | Artifacts + ingest |
| Open-Legal-Products/mike | **AGPL-3.0** | Product spec / screenshots in your head only. **Zero source.** |
| OpenContracts and other AGPL legal tools | AGPL | Do not vendor |
| anylegal-oss | MIT + extra terms | Do not copy until extra terms are read and accepted in writing |

If you adapt MIT/Apache files: keep license notices, do not take their product name, rewrite identifiers to Donna.

---

## 7. Phases

Do these in order. Each phase lists files, contract, and DoD.

### Phase 1 — Durable harness + tool loop

**Why first:** nothing else matters while specialists are one-shot scripts.

**Touch**

- `packages/harness/` (add graph runtime; keep `policy.py`)
- `packages/harness/donna_harness/plan.py` (retire keyword `plan_turn` as the live path; keep Plan/PlanStep types if useful)
- `apps/api/donna_api/orchestrate.py` (approve/reject/persist stay; execution goes through graphs)
- `apps/api/donna_api/sandbox.py` (wrap tools for the graph)
- `apps/api/donna_api/llm.py` (tool-calling chat if the configured model supports it; otherwise JSON-tool fallback)
- `apps/api/donna_api/jobs.py` / worker (long runs)
- `apps/api/requirements` or equivalent deps — add `langgraph` + checkpointer extra
- Alembic: checkpoint / run-state tables if not already covered by `AgentRun` / `AgentTask`

**Contract**

- Add LangGraph with Postgres checkpointer.
- Graphs to create now: `assistant` (required), `workforce` (skeleton OK if assistant loops).
- Assistant loop: model ↔ closed tools until it stops or hits max turns.
- Plan-approve remains an `interrupt()` / existing awaiting_approval gate. Do not auto-run tools before approve.
- Stream events: `plan`, `tool_start`, `tool_end`, `citation`, `artifact`, `token`.
- CoS is still the only user-facing agent.
- No bash. No web.

**DoD**

- [ ] Keyword planner is not on the live Assistant path.
- [ ] A matter chat can call `vault_search` then `read_file` then `write_output` in **multiple turns** inside one approved run.
- [ ] Run state survives API restart (checkpoint).
- [ ] Forbidden tool in a plan is still 403 / `ToolDenied`, never added.
- [ ] No outbound call unless inference `base_url` is configured.
- [ ] Unit tests for policy + a recorded fake-LLM loop (no network).

**Stop if:** you cannot call tools without opening network, or you replace the sandbox with unconstrained bash.

---

### Phase 2 — Unstub Review Tables

**Why second:** this is the first feature a lawyer will trust. Current runner is a stub.

**Touch**

- `apps/api/donna_api/review_tables.py` — delete `run_review_stub` behavior
- `apps/api/donna_api/routers/review.py` — **this is the live router** (`main.py` `_mount_v1` includes `review`). `POST /review-tables/{id}/run` currently calls `run_review_stub` and can return `mode=stub`
- `apps/api/donna_api/routers/reviews.py` — duplicate/unmounted path; `_run_cell` → `run_specialist(reviewer)` one-shot, no quote verify. Unify onto one runner and do not leave two semantics
- `apps/api/donna_api/jobs.py` — fan-out per file or per cell
- `apps/api/donna_api/citations.py` — persist real pins on cells
- `apps/api/donna_api/docx_export.py` — keep CSV; add XLSX export
- `apps/web-next/lib/review-tables.tsx`

**Contract**

Each cell:

1. Restrict retrieval to that `file_id`.
2. `extract_field` with the column prompt.
3. `verify_span` against the file. If the quote is not in the file, value = `not found` (or empty) and pin is null. Never invent a locator.
4. Store `{file_id, locator, quote, start, end}` when verified.
5. Lawyer can override a cell; overrides are audited.
6. Export XLSX with one row per file and columns from schema.

Do not call a public host. Use the matter’s configured extract route (cheap local model).

**DoD**

- [ ] Grep finds no `(stub)` write path in `review_tables.py`.
- [ ] Two PDFs + columns “Governing law” and “Term” produce two rows of real extractions or explicit `not found`.
- [ ] Every non-empty cell has a pin whose quote is a substring of the source file.
- [ ] XLSX download opens in Excel/LibreOffice with those columns.
- [ ] Empty matter does not fabricate source documents.

**Stop if:** cells still contain the word `stub`, or pins point at filenames instead of quotes.

---

### Phase 3 — Challenger, parallel workers, streamed timeline

**Why:** this is what makes the product feel intelligent instead of sequential glue.

**Touch**

- workforce graph in `packages/harness`
- worker registry (today: `orchestrate.py` + any `workers` module)
- `apps/api/donna_api/routers/chat.py`, `routers/runs.py`
- `apps/web-next/lib/legal-assistant.tsx`, `lib/stream.ts`, `lib/agents.tsx`

**Contract**

Workers (create as real tool-loop nodes, not job titles):

- `retriever`
- `reviewer`
- `challenger` (new: attack assumptions, demand citations, reject unverified claims)
- `drafter`
- `tabular_extractor` (used by phase 2; can land here if phase 2 called it inline)
- `researcher` (vault-only until phase 7)

Rules:

- Independent steps run in parallel.
- Merge is explicit. Conflicts surface to CoS, not last-write-wins chat.
- Challenger runs on draft before the lawyer sees it.
- UI shows a plan card + live worker cards + artifacts. No silent spinner-then-blob.

**DoD**

- [ ] A “review this NDA and draft counsel notes” plan can run retriever+reviewer in parallel.
- [ ] Challenger can strip or flag an unverified sentence.
- [ ] SSE/UI shows per-worker start/end and citations as they appear.
- [ ] Lawyer still never chats a specialist directly.

**Stop if:** workers remain one `complete_chat` over pre-fetched hits.

---

### Phase 4 — Matter workspace UI

**Why:** the current UI looks like an admin console because `package.json` has no design system and the chrome is two giant TSX files.

**Touch**

- `apps/web-next/package.json` — add Tailwind, shadcn/Radix, lucide, TanStack Table
- `apps/web-next/app/globals.css` — tokens, do not keep a 27KB one-off theme as the long-term system
- `apps/web-next/lib/shell.tsx`, `legal-assistant.tsx`, `panes.tsx`
- Split those files. Do not grow them.
- Freeze `apps/web/` (README note: legacy, not served as primary).

**Contract**

Matter is the unit of work. Layout:

```text
[ Matters list ]
[ Matter chrome: title, parties, status ]
    Tabs: Docs | Assistant | Review | Artifacts | Runs
    Docs: file list + viewer that citation pins can scroll/jump
    Assistant: composer + plan card + worker timeline + citation drawer
    Review: real grid (TanStack), not a form pretending to be a table
    Artifacts: downloadable docx/xlsx produced by runs
    Runs: audit log of graphs
```

Keep existing routes working. Do not add Command Center features. Do not clone Open WebUI.

**DoD**

- [ ] `package.json` includes Tailwind + a Radix/shadcn stack.
- [ ] Citation click opens the source document at the pin (best-effort page/locator).
- [ ] Plan + worker timeline is visible during a run.
- [ ] `apps/web` is documented as frozen / not the Compose primary UI (already true for Compose; make it explicit in README).
- [ ] No new top-level nav items.

**Stop if:** you restyle chat and call it done without matter-centric layout.

---

### Phase 5 — Playbooks + OOXML redline

**Why:** Harvey Contract Intelligence is playbook-vs-contract + redlines + memo, not three step labels.

**Touch**

- `apps/api/donna_api/playbook_defs/` — replace NDA outline; add MSA + DPA
- `apps/api/donna_api/playbooks.py`, `routers/playbooks.py`
- playbook graph + redline graph
- `apps/api/donna_api/docx_export.py` or new `apps/api/donna_api/redline.py`
- new skills under `skills/` e.g. `extract_clauses`, `redline_docx`, `draft_counsel_memo`

**Playbook YAML contract** (evolve `nda.yaml`; do not stay at labels):

```yaml
key: nda
name: NDA review
jurisdiction: AU+common-law
issues:
  - id: definition_confidential_information
    prompt: What is included / excluded from Confidential Information?
    severity: high
    position: Firm prefers explicit exclusions for residual knowledge.
    fallback: Narrow to marked information only.
  - id: term
    prompt: How long do non-use / non-disclosure obligations last?
    severity: medium
    position: Prefer 2–3 years after disclosure.
redline: true
outputs:
  - counsel_memo.docx
  - redline.docx
  - review_table
gates:
  - after: extract
    type: lawyer_approve
```

Pipeline: retrieve → classify vs issues → extract table → redline docx → compile memo → challenger → lawyer approve.

Start set: **NDA, MSA, DPA** only.

**DoD**

- [ ] NDA playbook produces `counsel_memo.docx` and a review grid, not markdown-only.
- [ ] When a source `.docx` exists, redline output contains tracked changes (w:del/w:ins or equivalent python-docx revisions).
- [ ] Every memo assertion either cites a verified pin or is marked as counsel inference.
- [ ] Playbook cannot promote to Libraries by itself (human promote stays).

**Stop if:** playbook is still three `task_class` labels.

---

### Phase 6 — Memory, Libraries RAG, Word on the same graphs

**Touch**

- new models/tables for Memory (user, matter, org scopes)
- chat/orchestrate injection of Memory
- `apps/api/donna_api/promote.py`, `routers/libraries.py`, retrieval index on approve
- `apps/office/` Word pane: call the same Assistant/playbook graphs; insert cited text; request redline

**Contract**

- Memory = standing instructions, not training. Examples: citation style, memo headings, “never use shall in client emails”, defined terms.
- Libraries: after human Approve, chunk + embed + mark indexed. Assistant `Library on` actually retrieves firm knowledge.
- Word pane is not a second chatbot. It is another client of the same graphs with the open document as extra context.

**DoD**

- [ ] A user Memory item affects the next Assistant run without being re-pasted.
- [ ] Promoting a precedent and enabling Library causes a hit in a later matter search.
- [ ] Word insert uses a verified citation payload already produced by the graph.
- [ ] Turning Library off restores vault-only retrieval.

**Stop if:** Library toggle does nothing, or Word pane wraps `/chat` with no document context.

---

### Phase 7 — Admin-gated online skills (optional)

Only after 1–6.

**Touch**

- `packages/connectors/`
- `skills/web_search`, `skills/fetch_url`
- admin UI provider flags
- optional connectors: AustLII, legislation.gov.au, CourtListener (public). Not Lexis.

**Contract**

- Default remains deny.
- Admin enable is explicit, audited, per-org.
- Researcher may use web only when the flag is on **and** the plan includes that tool **and** the lawyer approved it.
- Still fail closed if the allowlist does not include the host.

**DoD**

- [ ] Fresh install: web_search still denied.
- [ ] Enabled org: approved plan can fetch an allowlisted URL and cite it.
- [ ] Disabled mid-run: subsequent tool calls deny.

---

### Phase 8 — Evaluation harness

**Touch**

- `evals/` (new) or `packages/harness/evals/`
- fixtures: 3–5 synthetic AU/common-law matters (NDA pack, lease, MSA)
- graders: citation-exists, cell-not-stub, playbook-issue-coverage

Use harvey-labs **public** task *ideas* and rubric style. Do not import any non-public corpus.

**DoD**

- [ ] `eval` command runs against a configured local model route.
- [ ] Citation verifier score and review-table `not found` vs hallucinated-locator rate are printed.
- [ ] A phase regression that reintroduces `(stub)` fails CI.

---

## 8. UI and API event schema (implement in phase 1, render in 3–4)

Stream objects the UI must understand:

```json
{ "type": "plan", "run_id": "...", "steps": [ { "id": "...", "worker_type": "reviewer", "label": "Review", "status": "awaiting_approval" } ] }
{ "type": "tool_start", "run_id": "...", "step_id": "...", "tool": "vault_search", "args": { "query": "..." } }
{ "type": "tool_end", "run_id": "...", "tool": "vault_search", "ok": true, "hits": 4 }
{ "type": "citation", "run_id": "...", "pin": { "file_id": "...", "locator": "p.3", "quote": "...", "start": 120, "end": 180 } }
{ "type": "artifact", "run_id": "...", "filename": "counsel_memo.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document" }
{ "type": "token", "text": "..." }
{ "type": "error", "message": "..." }
```

Do not invent a second event dialect per router.

---

## 9. Skills to add (phases 2–5)

Keep SKILL.md format. Put packs under `skills/<name>/SKILL.md`.

| Skill | Phase | Default |
|---|---|---|
| `read_matter_files` | exists | on |
| `search_vault` | exists | on |
| `cite_sources` | exists — add verify | on |
| `write_deliverable` | exists — prefer docx | on |
| `extract_field` | 2 | on |
| `extract_clauses` | 5 | on |
| `redline_docx` | 5 | on |
| `draft_counsel_memo` | 5 | on |
| `build_review_table` | 2 | on |
| `web_search` | 7 | **off** |
| `fetch_url` | 7 | **off** |
| `bash_sandbox` | never in this upgrade | **off** |

Do not add 67 theatrical agents. Quality over inventory.

---

## 10. Tests an agent must run

Minimum, every phase:

```bash
# API / harness
cd apps/api && pytest -q
# or the repo's documented test entrypoint if different

# Web typecheck after phase 4
cd apps/web-next && npx tsc --noEmit
```

Add tests as you go:

- `tests/harness/test_policy.py` — forbidden tools denied
- `tests/harness/test_tool_loop.py` — fake LLM multi-turn
- `tests/review/test_no_stub.py` — no stub string; quote substring check
- `tests/playbook/test_nda_schema.py` — issues present, outputs listed
- `tests/cite/test_verify_span.py` — planted quote hits; mutated quote misses

Do not require a live GPU for unit tests. Use recorded fixtures.

---

## 11. Definition of done for the whole upgrade

The upgrade is done when all of the following are true on a local Docker install with a configured local model endpoint:

1. Keyword planner is dead on the live path.
2. Assistant runs a multi-turn closed-tool loop inside a matter.
3. Review Tables never write `(stub)` and export a real XLSX.
4. NDA playbook emits `counsel_memo.docx` + optional redline + grid.
5. Citations in those artifacts survive `verify_span`.
6. UI is matter-centric with plan/worker/artifact chrome and a component kit.
7. `apps/web` is frozen; Compose still serves `apps/web-next`.
8. Memory and Libraries-on retrieval work.
9. Fresh install still has web/bash/MCP off.
10. Eval fixtures fail if stubs or unverified citations return.

Until then, Donna is still a control plane. Do not declare parity with Harvey.

---

## 12. Suggested first command for the next agent

```text
1. Read docs/upgrade-instructions.md (this file), docs/architecture.md, packages/harness/README.md.
2. Confirm smoking guns still exist on current main.
3. Create branch upgrade/phase-1-langgraph-harness.
4. Execute Phase 1 only.
5. Open a PR with the Phase 1 DoD checklist filled.
```

Do not “also quickly fix the UI” in the same PR.

---

## Phase status

| Phase | Name | Status |
|---|---|---|
| 1 | Durable harness + tool loop | not started |
| 2 | Unstub Review Tables | not started |
| 3 | Challenger + parallel + stream | not started |
| 4 | Matter workspace UI | not started |
| 5 | Playbooks + OOXML redline | not started |
| 6 | Memory + Libraries RAG + Word graphs | not started |
| 7 | Admin-gated online skills | not started |
| 8 | Evaluation harness | not started |

Update this table in the same PR that completes a phase.
