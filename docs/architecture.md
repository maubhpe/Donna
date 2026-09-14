# Architecture

Donna is a local-first Harvey.AI-like legal work platform. The model is replaceable. The product is Vault, sandbox, citations, Word (later), walls, audit, and admin.

```
[ Web ] ----HTTP----> [ FastAPI control plane ]
                           |        |        |         |
                      Postgres   Redis   Object S3   Vector plugin
                           |
                      [ Worker ]  ingest / embed / agent runs
                           |
                      [ Inference base_url from config only ]
```

## Trust zones

| Zone | Role |
| --- | --- |
| Control plane | API owns policy. UI never talks to models, S3, or the vector DB. |
| Data plane | Object store holds blobs. Vector DB holds embeddings. Postgres holds metadata. |
| Inference | Operator-configured private endpoint via LiteLLM-class task-class routes. Empty by default (no public OpenAI / no phone-home). |
| Sandbox (P1+) | Matter snapshot; documents read-only; **Matter Outputs** writable (`{matter_id}/outputs/…`); Library shelf read-only for templates/sources; network off. |
| Egress | Fail-closed allowlist on every outbound call, including OpenAI SDK, gateway routes, and per-agent fallback (assert after loopback rewrite). |

## Processes

- `apps/web-next` — Compose `web` service (Next.js App Router; served on host loopback:3000).
- `apps/web` — legacy Python donna_web kept in tree (not the Compose primary UI).
- `apps/api` — FastAPI. `/health` and `/ready` load `DONNA_CONFIG`.
- `apps/worker` — ARQ on in-cluster Redis (DB poll fallback if `arq` is missing).
- `packages/harness` — sandbox policy, SKILL.md, Legal Assistant planner.
- `packages/skills` — pack loader for `skills/*/SKILL.md`.
- `packages/connectors` — Graph, MCP, generic HTTP, web_search, fetch_url remain off; enable refused.
- `apps/office` — Word task pane served at `/office` on the API.
- `skills/*/SKILL.md` — catalog packs (firm + system). Closed tools (sandbox allowlist): `vault_search`, `read_file`, `list_files`, `grep_files`, `write_output`, `edit_output`, `cite`, `produce_office`. Typical enabled packs: read_matter_files, search_vault, cite_sources, write_deliverable, produce_office (DOCX/XLSX/PPTX/CSV + Library Form-Template fill; NL aliases such as fill_form / draft_docx). Admin-gated egress (default Off until System Tools enable + endpoint): web_search, fetch_url, graph, mcp, http. Forever forbidden: bash, bash_sandbox. Administration → **System Tools** is a Tools-first catalog (one card per closed tool; influence editable; aliases secondary). Administration → **Skills** Enable/Disable gates firm packs into Legal Assistant runs. Workflow stage binds use the same closed catalog.

## Multi-agent

Lawyers chat with **Legal Assistant** (default Chat Agent instructions). LA plans and may coordinate **Specialist Worker** agents. Specialists answer only to LA — they never face the user — and run in a network-off sandbox with closed tools. Per-agent fallback is allowlist-gated.

## Phases on disk

Historical labels P0–P3 remain in older notes. Shipped product: local auth + matter vault + cited Legal Assistant chat; Office/PDF read from Matter and Library; produce/fill → Matter Outputs only; Admin Skills / Models; Chat Agent / Worker Agent name/instructions under User → Settings; Review Tables; Workflows canvas; Word add-in path; connectors off until named.
