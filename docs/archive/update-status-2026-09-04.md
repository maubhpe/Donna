# Archived — upgrade status (2026-09-04)

> **Superseded.** This file tracked the 2026-09 workforce / Team-chip upgrade track. Shipped product removed the LA Team/Workforce toggle (always Single; pipelines live in Workflows). Kept for history only. See root [README](../../README.md) and [product-ui.md](../internal/product-ui.md) for current lawyer surfaces.

---

# Donna upgrade status

This file is the **source of truth** for what is done, what is pending, and what is Test Pending / Not Performed.

`docs/internal/upgrade-instructions.md` is the execution spec (phases, contracts, stop rules).
Agents must read **this file after the spec** and treat the tables here as current progress. Do not treat the Progress table inside `upgrade-instructions.md` as live status unless it matches this file.

Last updated: 2026-09-04 (PR #4 / branch `up-3-workforce`).
Live Beast/Ollama (`gpt-oss:20b`) checks: **Test Pending / Not Performed** unless a row says otherwise. Do not block coding on live model replies.

---

## How to use this file

1. Read `docs/internal/upgrade-instructions.md` for the contract of the current phase.
2. Read this file to see what already landed and what is still open.
3. Execute **one phase per branch/PR**. Do not start phase N+1 until this file marks phase N code-complete (live Ollama may stay Test Pending).
4. After landing work, update **this file first**, then the pointer sentence in `upgrade-instructions.md`.

---

## Phase board

| Phase | Spec | Code | Merged to `main` | Live Ollama | Notes |
|------|------|------|------------------|-------------|-------|
| 1 LangGraph harness + tool loop | `upgrade-instructions.md` §6 Phase 1 | done | **yes** — PR #2 (`0fcf5627`) | Test Pending / Not Performed | Production planner is `run_tool_loop`. Writes interrupt/resume on `AgentRun`. Forbidden tools denied in unit tests. Live citation-on-vault + memo `write_output` against beast not run. |
| 2 Review Tables unstub | §6 Phase 2 | done with leftovers | **yes** — PR #3 (`0e1e5032`) | Test Pending / Not Performed | `run_review_table` + `extract_field`/`verify_span` + XLSX export. Unit test recovers `$1,000,000` cap. Mounted router is `routers/review.py`. |
| 3 Challenger + parallel + stream | §6 Phase 3 | **in progress on PR #4** | no | Test Pending / Not Performed | Harness graph + challenger landed. Journal hook + SSE/UI timeline still thin. |
| 4 Matter UI kit + freeze `apps/web` | §6 Phase 4 | not started | no | n/a | Do not start until Phase 3 is marked code-complete here. |
| 5 Playbooks + OOXML redline | §6 Phase 5 | not started | no | n/a | `nda.yaml` is still three labels. |
| 6 Memory + Libraries RAG + Word graphs | §6 Phase 6 | not started | no | n/a | Libraries `rag_indexed` stays false until human approve. |
| 7 Admin-gated connectors | §6 Phase 7 | not started | no | n/a | Default remains fail-closed. |
| 8 Eval harness | §6 Phase 8 | not started | no | n/a | |

---

## Phase 1 — done (merged)

Landed on `main`:

- `packages/harness/donna_harness/loop.py` — `run_tool_loop` is `PRODUCTION_PLANNER`
- `packages/harness/donna_harness/graphs.py` — named `assistant` graph wraps the loop
- `apps/api/donna_api/assistant.py` + `routers/assistant.py` — persist `LoopState` on `AgentRun`
- `apps/api/donna_api/llm.py` — `complete_chat_tools` for Ollama tool-calling
- `apps/api/tests/test_harness_loop.py` — planner identity, citation loop, write interrupt, forbidden tools
- `langgraph` pinned in `apps/api/requirements.txt`

Still open against the spec DoD:

- Live "what is the liability cap?" with a real vault pin on beast: **Test Pending / Not Performed**
- Live memo → `write_output` on beast: **Test Pending / Not Performed**
- Durable LangGraph Postgres checkpointer (today: `AgentRun.payload_json` + in-process MemorySaver)

---

## Phase 2 — done (merged) with leftovers

Landed on `main`:

- `apps/api/donna_api/extract.py` — deterministic `extract_field` + `verify_span`
- `apps/api/donna_api/review_tables.py` — `run_review_table` (no `(stub)` cells), `export_table_xlsx`
- `apps/api/donna_api/routers/review.py` — `POST /v1/review-tables/{id}/run` → `run_review_table`, `mode=extract`; export is XLSX
- `skills/extract_field/SKILL.md`
- `apps/api/tests/test_review_tables.py` + fixture phrase `The liability cap is $1,000,000 per claim.`

Leftovers (not Phase 3 blockers):

- `apps/api/donna_api/routers/reviews.py` is **unmounted** and still has `_run_cell` / `run_specialist`. Live API is `routers/review.py`.
- Review Tables UI button still says "Export CSV"; response is `.xlsx`.
- Live extract quality on `gpt-oss:20b`: **Test Pending / Not Performed** (runner itself does not call a model).

---

## Phase 3 — in progress (PR #4, `up-3-workforce`)

Already on the branch:

- `packages/harness/donna_harness/challenger.py` — drops claims whose quote is not in the source
- `packages/harness/donna_harness/workforce_graph.py` — `run_workforce`: parallel retrieve + review, then challenge, then merge
- Events are `worker_id` / `worker_type` / `tool` / `status` only (no prompts, no vault bytes)
- `apps/api/tests/test_challenger_workforce.py` — keeps `$1,000,000`, drops invented `$20,000,000`
- Workforce remains opt-in (`workforce=true` / Team chip). No bash / MCP / web_search.

Still to land on this PR:

- [ ] `execute_workforce_run` calls `run_workforce` / `challenge_claims` so a Team journal run has ≥2 specialist steps + merge (keep mid-run Review gate)
- [ ] SSE / `stream.ts` worker event types (`worker_id`, `tool`, `status`)
- [ ] Legal Assistant shows a live worker timeline, not only final markdown
- [ ] `step_out` / journal payload includes worker id + tool + status for the UI
- [ ] Live Team run on beast: **Test Pending / Not Performed**

Do **not** import CAMEL or Electron.

---

## Phase 4–8 — not started

Do not start Phase 4 until Phase 3 is marked code-complete in this file (live Ollama may remain Test Pending).

Known pre-existing gaps the later phases own:

- `apps/web-next/package.json` is still next / react / react-dom only (Phase 4)
- `apps/web` legacy Python UI still present (freeze in Phase 4)
- `playbook_defs/nda.yaml` is three labels (Phase 5)
- Libraries items ship with `rag_indexed` always false (Phase 6)
- Connectors refused (Phase 7)
- No eval harness (Phase 8)

---

## Standing operator rules (from the user)

- Model provider: local Ollama Docker. Default model: `gpt-oss:20b`.
- Whatever needs testing on Beast/Ollama: mark **Test Pending / Not Performed** and move on.
- Stop and ask only if a coding piece depends on the **exact** reply from `gpt-oss:20b`.
- Fail-closed. No silent cloud fallback. No public OpenAI default.
- Apache-2.0. Never paste AGPL (`Open-Legal-Products/mike`).

---

## Merged PRs this upgrade

| PR | Title | Merge SHA (short) |
|----|-------|-------------------|
| #1 | upgrade-instructions.md | on `main` (docs) |
| #2 | Phase 1 LangGraph harness | `0fcf5627` |
| #3 | Phase 2 Review Tables | `0e1e5032` |
| #4 | Phase 3 challenger + workforce | open on `up-3-workforce` |
