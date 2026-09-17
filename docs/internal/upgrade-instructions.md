> **Historical execution spec.** Phases below describe an earlier upgrade track (including opt-in workforce / Team). **Shipped posture:** Legal Assistant always Single (no Team chip); Send is approval; multi-step jobs use **Workflows** canvas; see [product-ui.md](product-ui.md) and [update-status.md](update-status.md). Keep Apache-2.0 / MIT — never AGPL. Use this file only as background for harness/playbook contracts; do not revive Team as the lawyer path.

---

# Upgrade instructions (for coding agents)

Read this file **end to end** before editing code. Then execute **one phase per branch/PR**. Do not start phase N+1 until phase N definition of done passes. If a check fails, stop and report the failing check plus the files you touched.

**Current tip posture** is summarized in [`docs/internal/update-status.md`](update-status.md). The long workforce-era checklist is archived at [`docs/archive/update-status-2026-09-04.md`](../archive/update-status-2026-09-04.md). This file remains an execution-spec archive (contracts / stop-ifs), not live Team-chip instructions.

This document turns Donna from a Harvey-shaped control plane (nav labels + FastAPI glue) into a matter-native legal work engine. It is an execution spec, not product marketing.

Audience: Grok Bot, Grok Build, Claude Code, Cursor, or this repo's connected Grok.

---

## 0. Operating rules

1. One phase per PR. Branch name `up-N-short-slug` (example: `up-1-langgraph-harness`).
2. Prefer small diffs that compile. Do not drive-by reformat, rename, or "improve" unrelated files.
3. Keep Python backend + TypeScript Next.js UI. Do **not** rewrite the stack in Go, Rust, Java, Electron, or a second backend language.
4. Keep Apache-2.0. Attribute any MIT/Apache code you adapt. **Never paste AGPL** (especially `Open-Legal-Products/mike`).
5. Fail-closed stays fail-closed. No silent cloud fallback. No public OpenAI default.
6. Do not enable `bash`, browser-use, Graph, generic HTTP, or MCP in phases 1-6.
7. Do not train or fine-tune a legal model. Route task classes across existing local endpoints.
8. Do not add nav cards or admin screens until phases 1-6 work.
9. Do not Kubernetes-first. Compose on the workstation stays the default. PCAI remap is later.
10. After each phase: update **[`docs/internal/update-status.md`](update-status.md)** (done / leftover / Test Pending) and add/adjust tests under `apps/api/tests/`. Do not treat the Progress table in this file as live status.

### Progress

**Do not use this table as live status.** Verify what is pending in [`docs/internal/update-status.md`](update-status.md).

| Phase | Status source |
|------|----------------|
| 1 LangGraph harness + tool loop | [update-status.md](update-status.md) |
| 2 Review Tables unstub | [update-status.md](update-status.md) |
| 3 Challenger + parallel + stream | [update-status.md](update-status.md) |
| 4 Matter UI kit + freeze `apps/web` | [update-status.md](update-status.md) |
| 5 Playbooks + OOXML redline | [update-status.md](update-status.md) |
| 6 Memory + Libraries RAG + Word graphs | [update-status.md](update-status.md) |
| 7 Admin-gated connectors | [update-status.md](update-status.md) |
| 8 Eval harness | [update-status.md](update-status.md) |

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
