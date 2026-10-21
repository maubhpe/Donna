# Architecture

Donna is a local-first legal work platform for a law firm. The model is replaceable; the product is the matter store, sandboxed closed tools, verified citations, audit, and Administration.

This page describes Donna **as it runs today** with Docker Compose (`deploy/compose.yml`) on a commodity Linux GPU box. Audience: Admin / System Admin.

## Commodity stack

```mermaid
flowchart TB
  subgraph DONNA["Donna (built from this repo)"]
    direction LR
    WEB["web<br/>donna-web:VERSION<br/>Next.js UI"]
    API["api<br/>donna-api:VERSION<br/>FastAPI control plane<br/>+ in-process model routing"]
    WRK["worker<br/>donna-worker:VERSION<br/>ingest / embed / runs"]
  end
  subgraph SUPPORT["Supporting containers (upstream images)"]
    direction LR
    PG["postgres:16-alpine<br/>metadata, run state"]
    RD["redis:7-alpine<br/>job queue"]
    MN["minio/minio:RELEASE.2024-12-18T13-15-44Z<br/>file bytes"]
    QD["qdrant/qdrant:v1.12.4<br/>vectors"]
  end
  subgraph HOST["Host stack underneath (not shipped by Donna)"]
    direction LR
    DOCKER["Docker Engine + Compose"]
    MODEL["Model server on host<br/>OpenAI-compatible URL"]
    NV["NVIDIA driver + container toolkit"]
    OS["Linux"]
  end
  WEB --> API
  API --> PG
  API --> RD
  API --> MN
  API --> QD
  WRK --> PG
  WRK --> RD
  WRK --> MN
  WRK --> QD
  API -. "INFERENCE__BASE_URL<br/>via host.docker.internal" .-> MODEL
  WRK -. "INFERENCE__BASE_URL" .-> MODEL
  DONNA --- DOCKER
  SUPPORT --- DOCKER
  DOCKER --- OS
  MODEL --- NV
  NV --- OS
```

### Donna processes (3 containers)

| Service | Image (default tag) | Built from | What it does |
| --- | --- | --- | --- |
| `web` | `donna-web:VERSION` | `deploy/Dockerfile.web` (`node:22-bookworm-slim`) | Next.js App Router UI (`apps/web`). Talks only to `api`. Published on host loopback `:3000`. |
| `api` | `donna-api:VERSION` | `deploy/Dockerfile.api` (`python:3.12-slim-bookworm`) | FastAPI control plane (`apps/api`): auth, matters, Library, retrieval, citations, policy, egress gate, Legal Assistant runs, in-process model routing. `/health` and `/ready`. Published on host loopback `:8080`. |
| `worker` | `donna-worker:VERSION` | `deploy/Dockerfile.worker` (`python:3.12-slim-bookworm`) | Background jobs (`apps/worker`): ingest, embed, queued runs. ARQ on Redis. |

`VERSION` is Donna's single version number, kept in [`docs/internal/VERSION`](internal/VERSION) (changelog: [`docs/internal/CHANGELOG.md`](internal/CHANGELOG.md)). Image tags default to that version (the stamped Compose default). An Admin can override the tag with `app.image_tag` in `donna.yaml` (rendered to `APP__IMAGE_TAG`); empty means the Donna version.

### Version source

Every version-bearing spot is stamped from `docs/internal/VERSION`: Compose defaults (`compose.yml`, `compose.pull.yml`, `update-3-donna.yaml`), `apps/web/package.json` (+ lockfile), the Office and Word add-in manifests (Word uses a four-part `MAJOR.MINOR.PATCH.0`), and `donna_shared/version.py`, which the api and web FastAPI apps import. `python3 deploy/version_sync.py --write` stamps them; `--check` (run by `install-docker.sh`, `update-docker.sh`, and the team test `test_version_sync.py`, kept outside the repo since 0.5.8) fails on any drift (9 spots). `config/donna.yaml.example` ships `app.image_tag: ""`, so it carries no version. A non-empty `app.image_tag` in an existing `donna.yaml` wins; the installer prints a note when it differs from VERSION.

### Supporting containers (4, upstream images)

| Service | Image | Purpose | Volume |
| --- | --- | --- | --- |
| `postgres` | `postgres:16-alpine` | Metadata, users, matters, journals, durable run state (resume), keyword index, optional pgvector. | `donna_pg` |
| `redis` | `redis:7-alpine` (AOF on) | ARQ job queue between `api` and `worker`. | `donna_redis` |
| `minio` | `minio/minio:RELEASE.2024-12-18T13-15-44Z` | S3-compatible object store for Matter Files, Matter Outputs, Library bytes. | `donna_minio` |
| `qdrant` | `qdrant/qdrant:v1.12.4` | Default vector store (`VECTOR__DRIVER=qdrant`, collection `donna_chunks`). | `donna_qdrant` |

All ports publish on `APP__BIND` (default `127.0.0.1`).

### Outside Docker

- **Model server** runs on the host (or another private host), not in Compose. Donna reaches it only by URL (`INFERENCE__BASE_URL`, empty by default; `host.docker.internal` maps to the host gateway for `api` and `worker`). Admin sets providers in Administration → Models.
- **Model routing is in-process** in Donna (`packages/shared-py/donna_shared/gateway.py`: task-class routes over configured base URLs, egress-checked). There is **no LiteLLM container** and LiteLLM is not a dependency.
- **No Ollama** (or any model server) ships in the images.
- **Docling is optional** and is **not installed** in the images. The ingest adapter (`apps/api/donna_api/ingest/docling_adapter.py`) uses it when present and otherwise falls back to the built-in parsers (pypdf / pypdfium2 / python-docx / openpyxl / python-pptx).

## Trust zones

```mermaid
flowchart LR
  subgraph Z1["User zone"]
    U["Browser"] --> W["web"]
  end
  subgraph Z2["Control plane"]
    A["api: auth, policy,<br/>retrieval, citations, runs"]
    EG{"Egress gate<br/>fail-closed allowlist"}
  end
  subgraph Z3["Data plane"]
    P[("Postgres")]
    M[("MinIO")]
    Q[("Qdrant")]
    R[("Redis")]
  end
  subgraph Z4["Inference (private endpoint)"]
    LLM["Host model server"]
  end
  subgraph Z5["Sandbox"]
    T["Closed tools only<br/>network off<br/>writes: Matter Outputs only"]
  end
  subgraph Z6["Admin-gated connectors (default Off)"]
    C["web_search / fetch_url /<br/>Graph / MCP / http"]
  end
  W --> A
  A --> P
  A --> M
  A --> Q
  A --> R
  A --> T
  T --> M
  A --> EG
  EG --> LLM
  EG -. "only when Admin enables<br/>and names endpoint" .-> C
```

| Zone | Role |
| --- | --- |
| User | Browser talks only to `web`; `web` talks only to `api`. UI never talks to models, MinIO, or the vector store. |
| Control plane | `api` (and `worker` for queued jobs) owns policy, auth, and every outbound call. |
| Egress gate | Fail-closed allowlist on every outbound call (OpenAI SDK, gateway routes, per-agent fallback), asserted after loopback rewrite. Default `EGRESS__NETWORK_MODE=private`; public endpoints need `EGRESS__ALLOW_PUBLIC_ENDPOINTS`. |
| Data plane | MinIO holds bytes. Qdrant (or pgvector) holds embeddings. Postgres holds metadata and run state. Redis holds the queue. |
| Inference | System Admin / Admin-configured private endpoint. Empty by default (no public vendor default, no phone-home). |
| Sandbox | Matter snapshot; Matter Files read-only; **Matter Outputs** write lane only (`{matter_id}/outputs/…`); Library never written; network off; closed tools only. |
| Admin-gated connectors | web_search, fetch_url, Graph, MCP, http stay Off until an Admin enables the tool and names an endpoint. |

## Harness

- **Tool loop:** custom closed-tool loop (`packages/harness/donna_harness/loop.py`, `run_tool_loop` / `resume_loop`). Tools-then-answer; skill-gated closed catalog.
- **LangGraph (optional wrapper):** `packages/harness/donna_harness/graphs.py` wraps the same loop as named graphs. LangGraph is installed in the `worker` image; the loop runs without it. Its in-memory checkpointer is not the durable store.
- **Durable resume:** interrupt / approve / resume state lives in Postgres (`AgentRun.payload_json`, `apps/api/donna_api/assistant.py`).
- **Workforce + challenger (opt-in):** per-run `workforce_mode` runs parallel specialists (`apps/api/donna_api/workforce.py`, `donna_harness/workforce_graph.py`); the challenger (`donna_harness/challenger.py`) drops claims whose quotes do not verify.
- **Playbooks:** sequential step runner (`apps/api/donna_api/playbooks.py`) that proposes a planned run; the User approves in Legal Assistant.

## Storage and retrieval

- **Queue:** ARQ on Redis; the worker falls back to polling Postgres when Redis/ARQ is unavailable (`apps/worker/donna_worker/main.py`).
- **Bytes:** MinIO (S3 API, path-style), bucket `donna`; Library under prefix `library`.
- **Vectors:** Qdrant by default (`retrieval/qdrant_driver.py`); pgvector driver available (`retrieval/pgvector_driver.py`).
- **Keyword:** Postgres full-text (`retrieval/fts.py`).
- **Merge:** keyword and vector hits merged with reciprocal-rank fusion (`rrf_merge`) before citations are enriched and verified.

## Processes

- `apps/web` — the one web folder (0.5.9): Compose `web` service (Next.js App Router; served on host loopback:3000), plus the Office add-ins below. The legacy Python web app is gone.
- `apps/api` — FastAPI. `/health` and `/ready` load `DONNA_CONFIG`.
- `apps/worker` — ARQ on in-cluster Redis (DB poll fallback if `arq` is missing).
- `packages/harness` — sandbox policy, SKILL.md, Legal Assistant planner.
- `packages/skills` — pack loader for firm/imported SKILL.md packs; ships the Firm Skills under `packages/skills/firm-skills/*/SKILL.md`.
- `packages/tools` — System Tool disk packs under `donna_tools/packs/*/SKILL.md`.
- `packages/connectors` — Graph, MCP, generic HTTP, web_search, fetch_url remain off; enable refused.
- `apps/web/office` — Word task pane served at `/office` on the API (image path `/app/apps/web/office`).
- `apps/web/word-addin` — Word add-in manifest template and `render_manifest.py`.
- `packages/skills/firm-skills/*/SKILL.md` — firm Skills only (firm-*); `paths.skills`, default `./packages/skills/firm-skills` (repo-root `skills/` before 0.5.8; that old default, from a live config or `PATHS__SKILLS`, is read as the new folder, and packs an Admin left in the old folder still load after the shipped ones; a custom path is used as given). System Tool packs: `packages/tools/donna_tools/packs/*/SKILL.md`. **Constitution A — closed tools** (always catalogued; skill-gated; sandbox allowlist): `vault_search`, `read_file`, `list_files`, `grep_files`, `write_output`, `edit_output`, `cite`, `produce_office`, plus CONST-T2 PDF/sidecar: `inspect_pdf_form`, `fill_pdf_form`, `ocr_document`, `render_pdf_page`, `run_sidecar`. Typical enabled packs include read_matter_files, search_vault, cite_sources, write_deliverable, produce_office (DOCX/XLSX/PPTX/CSV + Library Form-Template fill; NL aliases such as fill_form / draft_docx). **Constitution B — Admin-gated egress** (default Off until System Tools enable + endpoint): web_search, fetch_url, graph, mcp, http. Forever forbidden: bash, bash_sandbox. Administration → **System Tools** is a Tools-first catalog (one card per closed + gated tool; influence editable; aliases secondary). Administration → **Skills** Enable/Disable gates firm packs into Legal Assistant runs. Workflow stage binds use the same closed catalog; each stage may also carry ad-hoc instructions, stored in the workflow definition JSON (no schema change) and fed into that stage's run.

## Multi-agent

Lawyers chat with **Legal Assistant** (default Chat Agent instructions). LA plans and may coordinate **Specialist Worker** agents. Specialists answer only to LA — they never face the user — and run in a network-off sandbox with closed tools. Per-agent fallback is allowlist-gated.

## Phases on disk

Historical labels P0–P3 remain in older notes. Shipped product: local auth + matter vault + cited Legal Assistant chat; Office/PDF read from Matter and Library; produce/fill (Office + PDF AcroForm) → Matter Outputs only (Library never written); Admin Skills / Models / System Tools; **Chat Agent / Worker Agent** name/instructions under **User → Settings** (no Agents admin door); composer chips (see [product rules](internal/product-rules.md)); Review Tables; Workflows canvas; Word add-in path; Admin-gated egress off until named.

## Constitution tools (A / B)

| Tier | Behaviour |
| --- | --- |
| **A — Closed** | Always in the System Tools catalog; skill-gated; local/network-off sandbox. Includes the original eight plus PDF inspect/fill/render, OCR stub, and allowlisted `run_sidecar`. |
| **B — Admin-gated** | Default **Off**. Admin enables under System Tools (On/Off cards for web_search, fetch_url, graph, mcp, http) and names an endpoint. Fail-closed until skill On **and** connector endpoint present; enabling a skill without an endpoint is refused. Fresh install cannot call the public web. General public egress also needs `egress.allow_public_endpoints`; inference uses Admin-configured provider URL only (no silent vendor default). |
| **Forever forbidden** | `bash`, `bash_sandbox` — Admin cannot enable. |

Write lane lock: filled/produced bytes land under `{matter_id}/outputs/…` only. Library object keys are rejected on write.
