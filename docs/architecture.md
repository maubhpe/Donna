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
| Sandbox (P1+) | Matter snapshot; documents read-only; **Matter Outputs** write lane only (`{matter_id}/outputs/…`); Library shelf never written (templates/sources read-only); network off. Preview/Fill may fetch vault bytes through the API (UI never talks to models or the vector DB). |
| Egress | Fail-closed allowlist on every outbound call, including OpenAI SDK, gateway routes, and per-agent fallback (assert after loopback rewrite). |

## Processes

- `apps/web-next` — Compose `web` service (Next.js App Router; served on host loopback:3000).
- `apps/web` — legacy Python donna_web kept in tree (not the Compose primary UI).
- `apps/api` — FastAPI. `/health` and `/ready` load `DONNA_CONFIG`.
- `apps/worker` — ARQ on in-cluster Redis (DB poll fallback if `arq` is missing).
- `packages/harness` — sandbox policy, SKILL.md, Legal Assistant planner.
- `packages/skills` — pack loader for firm/imported `skills/*/SKILL.md`.
- `packages/tools` — System Tool disk packs under `donna_tools/packs/*/SKILL.md`.
- `packages/connectors` — Graph, MCP, generic HTTP, web_search, fetch_url remain off; enable refused.
- `apps/office` — Word task pane served at `/office` on the API.
- `skills/*/SKILL.md` — firm Skills only (firm-*). System Tool packs: `packages/tools/donna_tools/packs/*/SKILL.md`. **Constitution A — closed tools** (always catalogued; skill-gated; sandbox allowlist): `vault_search`, `read_file`, `list_files`, `grep_files`, `write_output`, `edit_output`, `cite`, `produce_office`, plus CONST-T2 PDF/sidecar: `inspect_pdf_form`, `fill_pdf_form`, `ocr_document`, `render_pdf_page`, `run_sidecar`. Typical enabled packs include read_matter_files, search_vault, cite_sources, write_deliverable, produce_office (DOCX/XLSX/PPTX/CSV + Library Form-Template fill; NL aliases such as fill_form / draft_docx). **Constitution B — Admin-gated egress** (default Off until System Tools enable + endpoint): web_search, fetch_url, graph, mcp, http. Forever forbidden: bash, bash_sandbox. Administration → **System Tools** is a Tools-first catalog (one card per closed + gated tool; influence editable; aliases secondary). Administration → **Skills** Enable/Disable gates firm packs into Legal Assistant runs. Workflow stage binds use the same closed catalog.

## Multi-agent

Lawyers chat with **Legal Assistant** (default Chat Agent instructions). LA plans and may coordinate **Specialist Worker** agents. Specialists answer only to LA — they never face the user — and run in a network-off sandbox with closed tools. Per-agent fallback is allowlist-gated.

## Phases on disk

Historical labels P0–P3 remain in older notes. Shipped product: local auth + matter vault + cited Legal Assistant chat; Office/PDF read from Matter and Library; produce/fill (Office + PDF AcroForm) → Matter Outputs only (Library never written); Admin Skills / Models / System Tools; **Chat Agent / Worker Agent** name/instructions under **User → Settings** (no Agents admin door); composer chips **Prompts | Playbook | Workflow | Fill | Preview**; Review Tables; Workflows canvas; Word add-in path; Admin-gated egress off until named.

## Constitution tools (A / B)

| Tier | Behaviour |
| --- | --- |
| **A — Closed** | Always in the System Tools catalog; skill-gated; local/network-off sandbox. Includes the original eight plus PDF inspect/fill/render, OCR stub, and allowlisted `run_sidecar`. |
| **B — Admin-gated** | Default **Off**. Admin enables under System Tools (On/Off cards for web_search, fetch_url, graph, mcp, http) and names an endpoint. Fail-closed until skill On **and** connector endpoint present; enabling a skill without an endpoint is refused. Fresh install cannot call the public web. General public egress also needs `egress.allow_public_endpoints`; inference uses Admin-configured provider URL only (no silent vendor default). |
| **Forever forbidden** | `bash`, `bash_sandbox` — Admin cannot enable. |

Write lane lock: filled/produced bytes land under `{matter_id}/outputs/…` only. Library object keys are rejected on write.
