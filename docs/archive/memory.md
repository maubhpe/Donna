> **Archived 2026-10-19 (DOCS-CONSOLIDATE, 0.5.1).** Kept for history only; not live rules. Team process: [TEAM.md](../internal/TEAM.md). Product rules: [product-rules.md](../internal/product-rules.md). Cut history: [CHANGELOG.md](../internal/CHANGELOG.md). Decision memory now lives only in the workbench file `.donna-team/memory.md`.

# Donna team memory (committed snapshot)

Workbench working copy may also live at `.donna-team/memory.md` (gitignored).
This file is the **committed** record of durable product/process locks.
Do not store secrets, hostnames, personal paths, or extra emails here.

## How to use

- Append dated decisions when CoS locks them with the user.
- Prefer one line per lock. Do not re-ask answered locks.

## Locked decisions

- (2026-09-14) Tool vs Skill: Tools = fixed-core backend functions; Admin may edit influence text + Revert to Default; core stays in code. Skills = fully editable (core + influence). System Tools never labels Tools as Skills.
- (2026-09-14) bash / bash_sandbox stay forever closed (FORBIDDEN).
- (2026-09-14) Admin-gated egress tools (web_search, fetch_url/http_fetch/http, graph, mcp) default Off until Admin enables + configures.
- (2026-09-14) LLM Providers: Admin-configured public IP:port / http(s) allowed via inference gate; empty URL still no call; no silent vendor default.
- (2026-09-14) LA chat model = lawyer robot picker (Admin-enabled assistant models); sticky until changed; UI shows model actually used. Worker and Embedder = Admin only.
- (2026-09-14) Complex Word content-control / empty-cell DOCX form fill: held pending user approach. PDF AcroForm inspect/fill is the constitution path in this slice.
- (2026-09-15) Constitution: **A** = closed-tools baseline (always on). **B** = Admin-gated tools (default Off).
- (2026-09-15) Visible composer chips only: Prompts, Playbook, Workflow, Fill, Preview. Chat/Worker under User → Settings; no Agents admin door.
- (2026-09-15) UI may fetch vault bytes through the API for Preview/Fill; UI does not talk to models or the vector DB; persist only via Matter Outputs.
- (2026-09-15) Git: CoS only GitHub writer; Reviewer grades workbench tree before push `origin/main`; no GitHub-PR review loop.
