# Donna

Donna is a **local-only** legal work application. It helps teams work matters with a vault, cited assistants, specialist workers, and optional Word insert/cite — on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

## What you get

| Area | Role |
|------|------|
| **Legal Assistant** | Chat with propose-plan → approve & run (or cancel), optional **Workforce** opt-in (multi-specialist roles; single-agent default), playbooks (e.g. NDA), human-gated promote-to-library, a visible run journal, matter-file uploads that index locally, and citation pins into those files |
| **Matters** | Case workspaces — documents, chats, and reviews for one matter in one place |
| **Libraries** | Shared firm knowledge (legislation, forms, precedents) via human-gated promote — not case files |
| **Workflows** | Saved multi-step work you can run on a matter |
| **Review Tables** | Compare documents side by side; pull answers from many files into one exportable grid |
| **Command Center** | Admins only — see how the firm is using Donna (usage, active matters, who’s busy) |
| **Word add-in** | Local Office.js task pane (no M365 cloud) |
| **Deploy** | Docker Compose, native installers, Helm/PCAI recipes |

Under the hood: API + worker + Next.js UI, local object storage, local vector store, LiteLLM-class task-class model routing (configured base URL only), fail-closed outbound allowlist, API on loopback by default (`127.0.0.1`).

## Install with Docker (default)

Prerequisites: Docker Engine and the Compose plugin.

```bash
./deploy/install-docker.sh
```

Or on Ubuntu/Debian:

```bash
./deploy/install.sh
# or: sudo ./deploy/install.sh
```

**On first install, Donna creates an instance settings directory for this machine** (separate from the product source). It is filled from the in-repo examples, and may also use environment variables, ask you interactively for a few values, or tell you which files to review. You can change those settings later (config file and/or Admin UI). Live passwords and keys stay in that instance directory — they are never part of the shared product source.

The installer does not overwrite an existing instance config, does not wipe data volumes, and does not download model weights automatically. The first image build may still need base images and packages from your network unless you mirrored them.

Details: [Docker install](docs/install-docker.md), [Ubuntu / Debian](docs/install-ubuntu.md), [Configuration](docs/configuration.md).

## Install without Docker (native)

Provide Postgres, Redis, local object storage, and Qdrant yourself (or point at private services you already run). Follow [docs/install-ubuntu.md](docs/install-ubuntu.md). Same rule: instance settings are created/updated at install time, then editable later.

## Using Donna

After install, open the Next.js UI (see `apps/web-next/README.md` for local Node startup). Sign in with the account created at install time.

**Left navigation:** Legal Assistant, Matters, Libraries, Workflows, Review Tables, then Recent Matters and Assistant History. Admins also see Administration (Model Providers, Storage, Knowledge, Users/Groups, Command Center). Agents and Skills live under the profile / Settings menu.

| Surface | What it’s for |
|---------|----------------|
| **Legal Assistant** | Compose and chat; optional **Workforce** chip (off by default — single-agent); **Propose plan** or start a **playbook** (NDA chip · Playbooks… · `/nda` / `/playbook`); **Approve & run** or **Cancel**; mid-run gates for sensitive steps; **Propose promote** → scrub → partner **Approve & publish** / **Reject**; watch job-title progress in the run journal; upload into the active matter vault (files are indexed locally for search); answers can show **citation pins** you open to the source span; models are chosen by task through your **local gateway** (nothing phones home unless an admin allows it); pick a workflow; quick actions (Cite · Search libraries · Read matter files · Draft deliverable). |
| **Matters** | Browse, create, and open **cases**. Each matter has its own vault — uploads are searchable for Legal Assistant cites. Search from the rail magnifying glass. |
| **Libraries** | Shared **firm knowledge** you can reuse (human-gated promote only). Case files belong in a Matter’s vault, not here. |
| **Workflows** | List enabled workflows and run one on a matter. Playbooks (like the NDA starter) start from Legal Assistant as approve-gated plans. |
| **Review Tables** | Compare documents side by side in a table. Pull answers from many files into one grid you can export. |
| **Recent Matters** | Matters you recently opened in this browser. |
| **Assistant History** | Past chat threads — continue one in Legal Assistant. |
| **Command Center** | Admins only. Usage, active matters, and who’s busy — download CSV on this host only. |
| **Administration** | Providers, storage, knowledge, users and groups (default role Lawyer). Inference routes stay local and fail closed until configured. |
| **Profile** | Display name and password change (local auth). |

More product notes for operators: [docs/product-ui.md](docs/product-ui.md). Developer HTTP surface reference (relocated from older README dumps): [docs/api-surfaces.md](docs/api-surfaces.md).

## More docs

- [Docker Compose install](docs/install-docker.md)
- [Ubuntu / Debian install](docs/install-ubuntu.md)
- [Configuration](docs/configuration.md)
- [Architecture](docs/architecture.md)
- [Product UI notes](docs/product-ui.md)
- [API surfaces (developers)](docs/api-surfaces.md)
- [Word add-in](docs/word-addin.md)
- [HPE PCAI](docs/install-pcai.md)

## License

Apache-2.0 for Donna original code. Do not paste AGPL sources into this tree.
