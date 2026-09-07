# Workflows scaffold (spec note)

Short product note only. No engine, no product code in this ticket.

## Purpose

Reusable **matter jobs** the lawyer starts from an open matter. Compose the job, hit **Send** — that is approval. There is **no** plan-interrupt / Approve & run gate (same posture as Legal Assistant playbooks).

Workflows are sequenced matter work: pick building blocks, run on the open matter, land cited outputs back in the matter store. Local-only.

## Out of scope (this scaffold)

- No workflow runtime / DAG engine
- No cloud orchestration
- No email, file-share egress, deploy, or push
- No vault work (vault held)
- No apps/ or packages/ changes in this ticket — docs only

## Building blocks (sequence, not a DAG ceremony)

Order lawyers already think in — wire later; name them now:

1. **Tools** — closed local capabilities the agent may call on a matter run
2. **Files** — matter store (case vault inputs / run outputs for that matter)
3. **Libraries** — opt-in firm shelf knowledge (Off by default; On only when the lawyer turns Library on for the run)
4. **Matters** — open matter context; every workflow run is matter-scoped
5. **Agent** — plan / delegate / act on the matter (Legal Assistant posture; specialists when Team)
6. **Skills** — user/firm catalog packs; import/create stays local; **SPDX MIT / Apache / BSD only** (no AGPL)

## Suggested sequenced steps (illustrative)

Example vertical slice a lawyer might publish and re-run — not a committed product path:

1. Open matter → pick review pack (matter files)
2. Agent reads pack with closed tools + optional Library
3. Skill-tied columns / review pass
4. Cited table (Review Tables–shaped grid) written back to the matter

Other jobs (draft memo, promote scrub, cite-only pass) reuse the same block order. Illustrative only.

## UI note

- **Workflows** sits in primary lawyer nav (with Legal Assistant / Matters / Libraries / Review Tables)
- Composer stays **≤4** visible chips; Workflows under **More…** when started from Legal Assistant
- Density over decoration — list, open matter, run; no instructional walls

## Open questions / next tickets

- Persist published workflow definitions (local store) vs. playbook-only shortcuts
- How Workflows list relates to Review Tables Run (shared job vs. separate surface)
- Skill allowlist enforcement on imported packs (MIT/Apache/BSD) at workflow bind time
- Matter output naming / overwrite rules for repeated runs
- Whether Team specialist steps are selectable per workflow or inherit Legal Assistant mode
