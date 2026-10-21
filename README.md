# Donna

Donna is a **local-only**  legal AI application. The Legal Assistant helps teams work on cases using Matter Files, optionally leverage Libraries that can be populated with documents (Legislation, Forms, Precedence, etc), and provides outputs as responses and/or as output documents. 
The application was designed to run on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

<img width="1772" height="928" alt="Donna-Home" src="https://github.com/user-attachments/assets/b4067407-4c3b-46a6-bd93-f09c404ca901" />

## What you get

| Area | Role |
|------|------|
| **Users Menu** | ------|
| **Legal Assistant** | Chat about a matter — **New chat**, compose and **Send**, composer chips for prompts, playbooks, saved workflows, Library and PDF forms, robot model pick, **Debug**, Matter Outputs download chips, and one-step **Approve** to promote into Libraries |
| **Matters** | Client cases — **Matter Files** plus **Matter Outputs** (filled/produced Office); search, edit, delete, and **Matter Home** (Overview · Docs · Assistant · Runs) |
| **Libraries** | Firm shelf / templates / sources — create/open libraries; **Choose files** then **Upload**; Office/PDF text is readable by Legal Assistant; filled or new Office files land as **Matter Outputs** |
| **Workflows** | Visual canvas — add/remove/rename stages; bind Tools/Skills; edit, save, run on a matter |
| **Review Tables** | Same questions across a set of **Matter Files**; each column has an instruction or **Skill** and its own **Library** choice (None / All / Some); **Run review** → one row per file with quotes + places; **Export** → **Matter Outputs**; **Delete** a table |
| **Admin Menu** | ------|
| **Command Center** | Admins only (under Administration) — see how the firm is using Donna (usage, active matters, who’s busy) |
| **Word add-in** | Local Office.js task pane (no M365 cloud) |
| **Deploy** | Docker Compose (main install) or Linux native (Ubuntu/Debian) |

Under the hood: local API and worker, Next.js UI, local file and search stores, models only where you configure them, outbound calls fail closed, API on local machine by default.

## Install with Docker (default)

Prerequisites: Docker Engine and the Compose plugin.

```bash
./deploy/install-docker.sh
```

To rebuild only the app containers (web/api/worker) on an existing Docker install — without recreating infra — run `./deploy/update-docker.sh` (see [Docker install](docs/install-docker.md)).

Or on Ubuntu/Debian:

```bash
./deploy/install.sh
# or: sudo ./deploy/install.sh
```

**On first install, Donna creates an instance settings directory for this machine, "donna-run"**. It is filled from the in-repo examples, and may also use environment variables, ask you interactively for a few values, or tell you which files to review. You can change those settings later (config file and/or Admin UI). Live passwords and keys stay in that instance directory — they are never part of the shared product source.

The installer does not overwrite an existing instance config, does not wipe data volumes, and does not download model weights automatically. The first image build may still need base images and packages from your network unless you mirrored them.

After a healthy Docker install, open the web app at **http://127.0.0.1:3000** (or your configured `app.bind` / `app.web_port`). Compose builds and serves it.

Details: [Docker install](docs/install-docker.md), [Ubuntu / Debian](docs/install-ubuntu.md), [Configuration](docs/configuration.md).

## Install without Docker (native)

Provide Postgres, Redis, local object storage, and Qdrant yourself (or point at private services you already run). Follow [docs/install-ubuntu.md](docs/install-ubuntu.md). Same rule: instance settings are created/updated at install time, then editable later.

## Using Donna

After install, open **http://127.0.0.1:3000** (or your configured `app.bind` / `app.web_port`) and Register with an email/password, the account becomes the first user with admin rights. Compose builds and serves the UI.

**Left navigation:** Legal Assistant, Matters, Libraries, Workflows, Review Tables, then Recent Matters and Assistant History. 
**Administration** is a separate expandable door at the bottom left (above **User**), it holds **Model Providers**, **Models**, **Object Storage**, **Vector DB**, **Users/Groups**, **Command Center**, **System Tools**, and **Skills**. 
**User** opens **Profile**, **Settings**, **Skills**, and **sign-out** 
**Admins** edit **Chat Agent** (default **Legal Assistant**) under **User → Settings**; model assignment is **Administration → Models** (**Chat Agent** / **Queue Worker Agent** / **Embedder Agent**).

Developer HTTP surface reference: [docs/api-surfaces.md](docs/api-surfaces.md).

## More docs

- [Docker Compose install](docs/install-docker.md)
- [Ubuntu / Debian install](docs/install-ubuntu.md)
- [Configuration](docs/configuration.md)
- [Architecture](docs/architecture.md)
- [API surfaces (developers)](docs/api-surfaces.md)
- [Word add-in](docs/word-addin.md)

## License

Apache-2.0 for Donna original code. Do not paste AGPL sources into this tree.
