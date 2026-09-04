# Donna

Donna is a **local-only** legal work application. It helps teams work matters with a vault, cited assistants, specialist workers, local Memory, firm Libraries, and a Word pane for insert and cite — on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

## What you get

| Area | Role |
|------|------|
| **Legal Assistant** | Chat about a matter — **New chat**, Library on/off, **Single** (default) or **Team**, propose a plan then approve or cancel (tools wait for your approve), multi-step closed runs with citations, playbooks for **NDA**, **MSA**, and **DPA** (issues list, counsel memo, and a Word redline with track-changes-style inserts and deletes — nothing auto-publishes to Libraries), and one-step **Approve** to publish into Libraries when you choose. With **Team** on: specialists can run in parallel waves, a challenger can push back on drafts before you accept, and you see live worker/job cards as work progresses — you still chat only with Legal Assistant / Chief of Staff |
| **Matters** | Case workspaces — search, edit, delete, and **Matter Home** (Docs · Assistant · Review · Artifacts · Runs · Memory). Open a matter and browse files, chat, reviews, deliverables, run history, and Memory in one place |
| **Memory** | Donna remembers useful context for your work (local) — standing notes for you, a matter, or the firm that carry into the next Assistant run |
| **Libraries** | Shared firm knowledge (legislation, forms, precedents). Turn **Library** on in Assistant to search that knowledge; promote into Libraries stays human-gated. Not case files |
| **Workflows** | Saved multi-step work you can run on a matter |
| **Review Tables** | Pull answers from many files into one grid; cells show real extracted answers or clear “not found”, with citations you can verify; export Excel |
| **Command Center** | Admins only — see how the firm is using Donna (usage, active matters, who’s busy) |
| **Word** | Local Word add-in / pane for insert and cite (no M365 cloud) — works with the open document on your machine |
| **Deploy** | Docker Compose, native installers, Helm/PCAI recipes |

Under the hood: local API and worker, Next.js UI, local file and search stores, models only where you configure them, outbound calls fail closed, API on this machine by default.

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

After a healthy Docker install, open the web app at **http://127.0.0.1:3000**. Compose builds and serves it — you do **not** run `npm run dev` yourself.

Details: [Docker install](docs/install-docker.md), [Ubuntu / Debian](docs/install-ubuntu.md), [Configuration](docs/configuration.md).

## Install without Docker (native)

Provide Postgres, Redis, local object storage, and Qdrant yourself (or point at private services you already run). Follow [docs/install-ubuntu.md](docs/install-ubuntu.md). Same rule: instance settings are created/updated at install time, then editable later.

## Using Donna

After install, open **http://127.0.0.1:3000** (or your configured `app.bind` / `app.web_port`) and sign in with the account created at install time. Compose builds and serves the UI — you do not need a separate Node process.

Python `apps/web` (donna_web) is **frozen / legacy** and is **not** the Compose primary UI. All product UI work goes in `apps/web-next/`.

Optional for UI contributors: local Node on `127.0.0.1:3001` is documented in `apps/web-next/README.md`.

**Left navigation:** Legal Assistant, Matters, Libraries, Workflows, Review Tables, then Recent Matters and Assistant History. Admins also see Administration (Model Providers, Storage, Knowledge, Users/Groups, Command Center). Agents and Skills live under the profile / Settings menu.

| Surface | What it’s for |
|---------|----------------|
| **Legal Assistant** | Compose and chat. **New chat** clears the thread and keeps the matter. Use **Library** (off by default) and **Single** / **Team** (**Single** is the default). With **Library** on, Donna can also search firm knowledge from Libraries; with it off, search stays on the matter vault. Propose a plan or start a playbook (**NDA**, **MSA**, or **DPA**), then **Approve & run** or **Cancel** — tools never run before you approve. After you approve, Donna can search and read matter files and draft in one run using only allowed tools, with citations. A playbook run walks the contract against the firm’s issues list and can deliver a counsel memo plus a Word redline (inserts and deletes in track-changes style). Playbook output stays on the matter — it does **not** automatically promote to Libraries. With **Team** on, Legal Assistant can run specialists in parallel waves; a challenger can push back on drafts before you accept; and you see live worker/job cards as work progresses. Chat stays through Legal Assistant / Chief of Staff only — not a second chat with specialists. **Promote** to Libraries is still one human **Approve** or **Reject** when you choose — no partner hand-off. Uploads land in the matter vault; answers can show citation pins. |
| **Matters** | Search, create, edit, or delete cases. Open a row to work it in Legal Assistant, or open **Matter Home** (Docs · Assistant · Review · Artifacts · Runs · Memory) — browse files, chat, reviews, deliverables, run history, and Memory in one place. |
| **Memory** | Donna remembers useful context for your work (local). Add standing notes for you or this matter (and firm-wide where allowed); they apply on the next Assistant run without re-pasting. |
| **Libraries** | Shared **firm knowledge** you can reuse. Promote from a matter stays human-gated (**Approve** / **Reject**). When **Library** is on in Assistant or Word, Donna can search that firm knowledge; when off, it stays on the matter vault. Case files belong in a Matter’s vault, not here. |
| **Workflows** | List enabled workflows and run one on a matter. Playbooks (**NDA**, **MSA**, **DPA**) start from Legal Assistant as approve-gated plans — not from Workflows. |
| **Review Tables** | Compare documents side by side in a table. Pull answers from many files into one grid; each cell shows a real extracted answer or clear “not found”, with citations you can verify. Export Excel. |
| **Word** | Local Word add-in / pane for insert and cite (no M365 cloud). Sign in on this machine, pick a matter, ask Donna with the open document as context, then insert the answer or citations into Word. |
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
