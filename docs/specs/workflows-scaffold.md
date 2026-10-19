# Workflows scaffold (spec note)

Product note for Workflows. Human README / `docs/internal/product-ui.md` carry the lawyer-facing summary.

## Purpose

Reusable **matter jobs** the lawyer starts from an open matter. Compose or pick a workflow, then **Send** / **Run** — that is approval. There is **no** plan-interrupt / Approve & run gate (same posture as Legal Assistant playbooks).

Workflows are sequenced matter work on a **visual canvas**: edit nodes/edges, save, run on the open matter, land cited outputs back in the matter store. Local-only.

## Building blocks

1. **Tools** — closed local capabilities the agent may call on a matter run
2. **Files** — matter store (case vault inputs / run outputs for that matter)
3. **Libraries** — opt-in firm shelf, picked in the Legal Assistant composer (not the matter bar); None / a chosen few / All, multi-select checkboxes
4. **Matters** — open matter context; every workflow run is matter-scoped
5. **Agent** — Legal Assistant plans/coordinates; Specialist Worker answers only to LA (never face the user)
6. **Skills** — user/firm catalog packs; same licence rule as all other code ([product rules → Licences](../internal/product-rules.md#licences))

## UI (current)

- **Workflows** in primary lawyer nav — visual canvas (`@xyflow/react`, MIT); edit + save + run; **no menu blurbs**
- Legal Assistant composer chips: see [product rules → Composer chips](../internal/product-rules.md#composer-chips). No Team/Single toggle
- Less decoration — list, open matter, run; no instructional walls; one canvas look
- **TU5 + TU6:** stage kinds Ingest / Research / Draft / Review / Produce — lawyer can **add** (multiples OK), **remove**, and **rename** stages. Select a stage and multi-select **Tools** (closed catalog, TU1) and/or **Skills** (enabled firm/user). Binds persist on the graph/steps and appear in run results.

## Open questions

- How bound tools/skills drive full stage execution beyond stub run results
- Delete/Backspace while rename input focused (park harden)
- How Workflows list relates to Review Tables Run (shared job vs. separate surface)
- Matter output naming / overwrite rules for repeated runs
