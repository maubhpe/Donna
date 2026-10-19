> **Archived 2026-10-19 (DOCS-CONSOLIDATE, 0.5.1).** Kept for history only; not live rules. Team process: [TEAM.md](../internal/TEAM.md). Product rules: [product-rules.md](../internal/product-rules.md). Cut history: [CHANGELOG.md](../internal/CHANGELOG.md). The live working rules and Clean/Prune moved to TEAM.md; hard stops moved to product-rules.md.

> **Partly historical execution spec.** **Operating rules (live)** below are current team/process law (with Clean/Prune and Hard stops). **Phases 1–8** further down are an upgrade-track **archive** — not live brakes. **Shipped posture:** Legal Assistant always Single (no Team chip); Send is approval; multi-step jobs use **Workflows** canvas; see [product-ui.md](../internal/product-ui.md) and [update-status.md](update-status.md). Keep Apache-2.0 / MIT — never AGPL. Do not revive Team as the User path.

---

# Upgrade instructions (for coding agents)

**Live law** starts at **Operating rules (live)** in this file, plus [`TEAM.md`](../internal/TEAM.md) Standards and living catalogs (`definitions.md` / `naming.md` / `reuse.md` / `descriptions.md`). Tip posture: [`docs/internal/update-status.md`](update-status.md).

Phases 1–8 below remain contracts/stop-ifs from an earlier upgrade track — treat them as archive background, not a gate list for current cuts.

Audience: Grok Bot, Grok Build, Claude Code, Cursor, or this repo's connected Grok.

---

## Operating rules (live)

1. Build the locked Description; obey TEAM Standards and living catalogs (definitions / naming / reuse / descriptions).
2. Prefer small diffs that compile; touch only what the cut needs.
3. Keep the Python API + TypeScript Next.js stack.
4. Keep Apache-2.0; attribute MIT/Apache you adapt.
5. Fail-closed and local-first stay the default.
6. Legal Assistant stays Single; Send is approval; multi-step work uses Workflows.
7. After a behavior land: update docs/internal/update-status.md and add/adjust API tests when behavior changes.
8. Compose on the workstation is the default install path; PCAI remap is later.
9. Route work across existing local model endpoints — do not train or fine-tune a legal model in this repo.

## Clean / Prune

1. Update living docs in place; do not pile superseding instruction files.
2. When replacing a feature or rule, remove superseded docs/code (or snippets) from main in the same cut when safe.
3. Large features may add files; do not leave orphans that teach the old path.
4. Archive headers mark history; live law is TEAM + these Op Rules + update-status.

## Hard stops

1. AGPL (no paste/vendor into Donna server code)
2. Silent cloud fallback / public OpenAI default
3. Unsolicited egress, email, deploy, or push
4. User-facing System plumbing — follow naming/definitions catalogs (no ban-list of slang here)

---

## 1. Goal

A lawyer can open a **matter**, **Send** a run, watch specialists work, and download:

- a cited `.docx` (tracked changes when the task is review/redline)
- an honest review-table `.xlsx` (every cell quoted or explicitly `not found`)

without the product being a chat box that happens to have a vault behind it.

Local-first: Ollama/vLLM now, MLIS later. MinIO now, X10000 later. Qdrant now, PCAI Qdrant later.

---

## 2. Hard constraints

Keep the existing control plane: FastAPI, ARQ, Postgres/Alembic, Redis, MinIO, Qdrant, Docling, fail-closed gateway, citation pins, SKILL.md, closed-tool policy, Send runs for matter work (firm Library publish stays an explicit Promote approve; no Approve & run composer gate), Next.js App Router, Word add-in path, Helm/Compose/PCAI recipes, local auth, Apache-2.0.

Do not: paste AGPL (`Open-Legal-Products/mike`), fork Open WebUI, vendor Eigent Electron/CAMEL, enable bash/MCP in phases 1-6, train a legal model, add 500 agents, redesign storage/vector/model adapters.

---

## 3. Smoking guns

Read `docs/architecture.md`, `docs/api-surfaces.md`, then **`docs/internal/update-status.md`** so you do not rewrite work already on `main`. Historical smoking guns (`plan.py` keywords, review stubs, `nda.yaml` three labels) describe the pre-upgrade shape; confirm against update-status before touching them.

---

## 4. Target runtime

Named graphs: `assistant`, `playbook`, `workforce`, `review_table`, `redline`.

Closed tools phases 1-6: `vault_search`, `read_file`, `list_files`, `grep_files`, `write_output`, `edit_output`, `cite`, plus `glob_files`, `extract_field`, `verify_span`, `redline_docx` when a phase needs them.

Never add in phases 1-6: `web_search`, `fetch_url`, `bash`, `bash_sandbox`, `graph`, `mcp`, `http`.

`verify_span`: a citation may enter a deliverable only if the quoted text exists in the retrieved chunk (exact or normalized whitespace).

---

## 5. License allow / deny

MIT/Apache may be depended on or adapted with attribution (LangGraph, Eigent patterns, Harvey Labs evals, doc-haus patterns, LQ citation-verifier mechanism, python-docx/openpyxl/Docling). **AGPL is forbidden** (`Open-Legal-Products/mike`, OpenContracts, AiWorkdeck). If a file is not clearly MIT or Apache-2.0, stop and ask.

---

## 6. Phases

Phase contracts are unchanged. Execute the next unfinished phase listed in [`docs/internal/update-status.md`](update-status.md).

- Phase 1 — LangGraph harness + tool-loop Assistant. Production planner is `run_tool_loop`. Forbidden tools stay denied. Matter writes proceed on Send (no plan-approve / Approve & run interrupt).
- Phase 2 — Review Tables actually run. `run_review_table` + `verify_span` + XLSX. No `(stub)` cells.
- Phase 3 — Challenger, parallel workers, streaming traces. Opt-in workforce. Events are worker id / tool / status only.
- Phase 4 — Matter workspace UI (Tailwind/shadcn; freeze `apps/web`). No new top-level nav.
- Phase 5 — Playbooks + OOXML redline (`nda.yaml` / `msa.yaml` / `dpa.yaml`). Tracked-change `.docx`.
- Phase 6 — Memory, Libraries RAG, Word on the same graphs. `rag_indexed` only after human approve.
- Phase 7 — Admin-gated connectors. Fresh install still cannot call the public web.
- Phase 8 — Eval harness. Local fixture suite, no phone-home.

Stop-ifs from the original spec still apply (no CAMEL/Electron, no Open WebUI fork, no 20 practice areas in phase 5, no Outlook/mobile in phase 6).

---

## 7. Product definition of done (after phase 6)

1. Install via Compose (`docs/install-docker.md`) and open `http://127.0.0.1:3000`.
2. Create a matter, upload two contracts.
3. Ask a question and click a citation into the file span.
4. Run a review table and export XLSX with no `(stub)` cells.
5. Send an NDA playbook run and download a tracked-change DOCX.
6. Confirm Admin → egress still fail-closed on a fresh instance.

---

## 8. PCAI later (out of scope)

Models → MLIS. Vectors → PCAI Qdrant. Objects → X10000. Compose → Helm (`docs/install-pcai.md`). Do not redesign the app around PCAI.

---

## 9. Starter prompt (paste into the coding agent)

```text
You are upgrading Donna (repo maubhpe/Donna-Grok).
1. Read docs/internal/upgrade-instructions.md (this spec).
2. Read docs/internal/update-status.md — that file is the source of truth for what is pending.
3. Execute the next unfinished phase only. Branch up-N-short-slug.
4. Do not copy AGPL. Do not enable bash/MCP. Fail-closed local-first.
5. Beast/Ollama live checks = Test Pending / Not Performed unless a coding piece needs the exact gpt-oss:20b reply.
6. After landing work, update docs/internal/update-status.md first.
```
