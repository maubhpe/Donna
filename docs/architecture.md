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
| Sandbox (P1+) | Matter snapshot, documents read-only, outputs writable, network off. |
| Egress | Fail-closed allowlist on every outbound call, including OpenAI SDK, gateway routes, and per-agent fallback (assert after loopback rewrite). |

## Processes

- `apps/web-next` — Compose `web` service (Next.js App Router; served on host loopback:3000).
- `apps/web` — legacy Python donna_web kept in tree (not the Compose primary UI).
- `apps/api` — FastAPI. `/health` and `/ready` load `DONNA_CONFIG`.
- `apps/worker` — ARQ on in-cluster Redis (DB poll fallback if `arq` is missing).
- `packages/harness` — sandbox policy, SKILL.md, CoS planner.
- `packages/skills` — pack loader for `skills/*/SKILL.md`.
- `packages/connectors` — Graph, MCP, generic HTTP, web_search, fetch_url remain off; enable refused.
- `apps/office` — Word task pane served at `/office` on the API.
- `skills/*/SKILL.md` — catalog packs. Enabled: read_matter_files, search_vault, cite_sources, write_deliverable. Disabled: web_search, fetch_url, bash_sandbox.

## Multi-agent

Users chat with Chief of Staff. CoS plans and may assign Retriever, Reviewer, Drafter, Researcher, or custom workers. Specialists run in a network-off sandbox with closed tools. Per-agent fallback is allowlist-gated.

## Phases on disk

P0: repo, config, installers, Compose, Helm, health. P1: auth, vault, cited CoS chat. P2: workers in use, skills CRUD, review tables, workflows, Admin skills/worker config. P3: Word add-in, connectors off, PCAI import recipes.
