# Descriptions (cut log)

Append-only log of CoS+user locked Descriptions after each land.
Shape rules: [`TEAM.md`](TEAM.md) §Standards → Description.
CoS or Documenter appends one row per landed cut (do not rewrite prior rows).

| date | tip | Audience | Description | Done-when | Out of scope |
|------|-----|----------|-------------|-----------|--------------|
| 2026-09-18 | `f820cfc` | — (standards) | STD-AUD Description: TEAM requires locked Description shape (Audience / Description / Done-when / Out of scope) before each cut. | (1) Shape fields present in TEAM; (2) plain-English Description rule bans system internals; (3) example Audience is `User:`. | Definitions / Naming / Reuse catalogs; CLEANUP-3 §0 |
| 2026-09-18 | `63fb171` | `Admin:` | TIDY-2 Vocabulary: seed definitions/naming; scrub product-ui LA to Matter Files / “added to this Matter” / quote location; Operator titles → Admin/System Admin; vault/bucket/pin/span/RAG stay Admin/System-only. | (1) definitions.md seeded; (2) naming.md forbids Operator + User-facing vault/pin/span/RAG; (3) product-ui LA aligned with TIDY-1 README; (4) descriptions.md row; (5) Operator-as-role gone from docs touched. | Op Rules + Clean/Prune; CP-PACK; mass API rename |
| 2026-09-18 | `f044d89` | `Admin:` | OP-RULES + Clean/Prune: live Operating rules, Clean/Prune, and Hard stops in upgrade-instructions; phases 1–8 remain archive; TEAM pointer to live Op Rules. | (1) Operating rules (live) + Clean/Prune + Hard stops present; (2) no live phase-gate / §0 in that section; (3) TEAM points at upgrade-instructions. | CP-PACK; mass renames; phase body rewrite; User UI |
| 2026-09-18 | `c065ddd` | `Admin:` | CP-PACK: System Tools under `packages/tools/donna_tools/packs/`; firm Skills under `skills/` + `packages/skills`; TEAM/living docs path pointers; no User README System Tool ids. | (1) root skills/ no longer mixes System Tools; (2) Admin System Tools + Skills still load; (3) TEAM/living docs point at new layout. | TIDY-3; User UI copy; new tools; TOOLS-UX behavior |
| 2026-09-18 | `b566628` | `User:` | TIDY-3: Matters / Libraries / Matter Docs show human file type · size (not raw MIME); Locator / Assistant place uses filename · Page/Section/Slide/Library — no File/Library/Thread IDs with Debug Off. | (1) lists show type · size; (2) place has no File/Library/Thread IDs Debug Off; (3) Reviewer PASS. | Debug On; Admin Debug; LA PDF inspect rewrite; full app-wide ID purge |
