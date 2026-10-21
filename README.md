# Donna

Donna is a **local-only** legal work application. It helps teams work matters with Matter Files, cited assistants, specialist workers, and optional Word insert/cite — on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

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

Under the hood: local API and worker, Next.js UI, local file and search stores, models only where you configure them, outbound calls fail closed, API on this machine by default.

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

**Look and feel:** surfaces use a soft continuous canvas with refined controls (icons, buttons, fields, cards). Lists and History refresh in place. Assistant replies sit on that canvas as readable markdown — **no bubble** around ordinary prose; tables and code use contained surfaces that stay inside the pane. **Legal Assistant** answers are **prose only** (no citation/stub chips as the reply). **Assistant History** and filled **Review Tables** cells may still open a right-hand panel with the quoted snippet and its place in the source. The left rail collapses and panes ease in with light motion (respects reduced-motion). **Prompts** menu: **Read/Show Matter Files**, **Draft New Document**. **Playbook** (labels **DPA** / **MSA** / **NDA**) prepares that playbook on the open matter and inserts the matching prompt; does not auto-Send. **Workflow** lists your saved workflows and inserts "Run the <name> Workflow for this matter"; it runs when you **Send**. **Use Library** is a composer control (**Use Library: None** / **(n)** / **All**). There is no Team/Single toggle. Model pick is a **robot** icon beside **(+)** upload (not a chip). **Debug: On/Off** sits in the composer chrome (not a chip). Administration stays under its own door.

| Surface | What it’s for |
|---------|----------------|
| **Legal Assistant** | Empty home greets **Hello, $user** (your Display Name). Compose and chat. The **Matter** picker and **New chat** sit in the bar at the top of the Legal Assistant pane. The composer at the bottom starts with its row of chips. **New chat** archives the current thread to **Assistant History**, clears the thread and composer, and starts a fresh chat on the **same matter**. Leave and return restores your **last open matter** in this browser (not a reset to **Your First Matter**). **Matter Files** are always available on the open matter. Composer **Use Library**: **None** / **All** / per-shelf — labels **Use Library: None** / **Use Library: (n)** / **Use Library: All**; selected shelves enrich the run (Office/PDF readable). User talks to Legal Assistant only. **Prompts**: **Read/Show Matter Files**, **Draft New Document**. **Playbook**: choosing **DPA** / **MSA** / **NDA** prepares that playbook on the open matter and inserts the exact prompt (DPA→“Run the Data Processing Agreement Playbook for this matter”; MSA→“Run the Master Services Agreement Playbook for this matter”; NDA→“Run the Non-Disclosure Agreement Playbook for this matter”); does not auto-Send — User may edit, then **Send**. **Workflow**: pick a saved workflow (**No saved workflows yet** if you have none) to insert "Run the <name> Workflow for this matter"; on **Send** it runs on the open matter and the reply gives one plain line per stage, with download chips for any saved files. The reply says the workflow **completed** only when every stage did what was asked. It says **finished with problems** if a stage didn't finish, a Skill or Tool you picked was turned off, a line says "Couldn't …", Research only listed the files, or Draft or Produce saved no file. A Research line only says it searched or read the files when it really did; otherwise it says what happened, for example "Listed 3 Matter Files but didn't search them." If no model is set up, a stage says so and saves nothing. **Fill PDF Form** writes work product as **Matter Outputs** (Library templates are never overwritten). Chat model is the lawyer’s **robot** picker (Admin-enabled **Chat Agent** models only) — sticky until you change it; the UI shows the model that actually ran. **Queue Worker Agent** and **Embedder Agent** models stay Admin-only under **Administration → Models**. **Debug: On/Off** in composer chrome shows extra run detail when On (not a chip). **Send** runs on the open matter — no plan-interrupt gate. **(+)** upload (or drag/drop onto the composer textbox — same path) posts assistant messages that the file was uploaded and **added to this Matter**. Ask in plain language to Draft, fill a Library template, or produce **DOCX** / **XLSX** / **PPTX** / **CSV** / PDF form output — work product lands as **Matter Outputs** (download chip on the reply); Library template bytes are never overwritten. **Promote** copies into Libraries as a firm-only item after one human **Approve** or **Reject**. Answers render as readable markdown **prose only** — no citation/stub chips as the visible reply (download chips still appear for **Matter Outputs**). |
| **Matters** | Search, create, edit, or delete cases. New empty firms start with a case stub titled **Your First Matter**. Rail lists collection buttons — expand for Title, Client, Description, **Matter Files**, and **Created / uploaded** (**Matter Outputs** — filled templates and produced Office/CSV on the Matter); empty sections say **None**. Library is a separate firm shelf of sources/templates — not Matter-linked and not a second Matter; open **Libraries** to browse. Open into Legal Assistant or **Matter Home** (Overview · Docs · Assistant · Runs). |
| **Libraries** | Create and open libraries; **files only** (no publish-text path). **Choose files** (one or many) then **Upload**; browse the full file list (scroll); view or delete files; modify or delete a library. Firm shelf for shared knowledge and **form templates** — separate from Matter Files; no Matter link. Uploaded Office/PDF becomes readable text for Legal Assistant. Filling a template or producing a new file writes **Matter Outputs** only — never mutates Library bytes. **Promote** from a matter still needs one human **Approve** or **Reject** and lands a firm-only copy with no Matter link / Matter metadata. |
| **Workflows** | Visual node/edge canvas (MIT `@xyflow/react`) to **edit**, **save**, and **run** a workflow on the open matter — no menu blurbs. Stage kinds **Ingest** / **Research** / **Draft** / **Review** / **Produce**: **add** (more than one of each OK), **remove**, and **rename** steps; each stage shows its name and **Remove**, then **Instructions (ad-hoc)**, then a picker for closed **Tools** and/or **Skills**. On a **Review** stage, the instructions become the question asked of the Matter Files, and each answer comes back with its quote and where it was found. On **Research**, **Draft** and **Produce** stages, your local model follows the instructions and any Tool or Skill picked on that stage. **Research** only reads: it uses the Matter Files and any Libraries you chose, never saves a file, and doesn't use the web unless an Administrator turns it on. Research only finds Library files that are on the shelf: files uploaded straight to a Library, and files promoted from a Matter once that promotion is approved. Only **Draft** and **Produce** save files, to **Matter Outputs**, and they never change Library files. Instructions on an **Ingest** (file intake) stage are kept as a note and don't change how files are added. **Save**, then **Run** on the matter; the result shows one plain line per stage with download chips for saved files (Run here uses the Matter Files only, since this screen has no Library picker). With nothing selected, the pane reads "Create, Select, or Delete a Workflow". **Delete** asks "Delete <name>? This cannot be undone." Start a saved workflow from this pane or from the **Workflow** chip in Legal Assistant. Playbooks still start from Legal Assistant with **Send** (no second approve). |
| **Review Tables** | Dense layout on a Matter. The list shows each table by name. Tick the **Matter Files** in the set (one row per file). A new table starts with three columns: **Extract**, **Risk** and **Library Compare** ("Highlight challenges in the matter file considering the selected Library", no Skill). Add/edit/delete columns; each **column action** binds enabled firm/user **Skills** or a plain instruction (no System Tool names on the bind). Every column has a **Library** button — **Library: None** (default), **Library: All**, or **Some** to pick Libraries from a checklist (shows **Library: <names>**, or **Library: Some (choose)** until you pick). **Save**, then **Run review**: each column reads only its own Libraries. A cell checked against a Library is answered by your local model from the column's instruction and those Libraries, and says agree / challenge / negate, with quotes and **places** from both the Matter File and the Library (page or slide where the file has one). A finding is shown only when both quotes are found word for word in their sources; otherwise the cell says **not found**. The model's own explanation isn't shown. If no model is available, the cell says it was matched by shared wording instead; the run note says how many cells were **checked against a Library**. Cells without a cite stay visible and marked **no cite**. Open a filled cell for quote + place. **Export** anytime writes a workbook to **Matter Outputs**. **Delete** (next to **Export** and **Run review**) asks "Delete <name>? This cannot be undone." Empty/load errors offer **Try again**; display errors remount cleanly. |
| **Recent Matters** | Matters you recently opened in this browser. |
| **Assistant History** | Past chat threads — conversation list and detail fill the remaining width to the scrollbar; continue one in Legal Assistant. Cards show summary + date/time (or Matter + date/time) and the model name only. |
| **Command Center** | Admins only (under **Administration**). Usage, active matters, and who’s busy — download CSV on this host only. |
| **Administration** | Bottom-left door above **User** (not primary lawyer nav; no explanatory menu body copy on Admin panes): Model Providers, **Models**, Object Storage, Vector DB, Users/Groups, Command Center, System Tools, **Skills**, **Debug**. **Object Storage** connects Matter Files / Matter Outputs and the Library shelf (Admin configures lanes — details in Admin/internal docs). **Model Providers** are connection-only (name/URL/key, Test, optional Bind Legal Assistant). **Models**: provider leads **Chat Agent** / **Queue Worker Agent** / **Embedder Agent**; enable models per provider (On/Off and All/None; auto-save; off until toggled). The Legal Assistant robot picker lists Chat Agent–enabled models as `Provider Name - Model`. Default in-app role is **User** (product copy may say lawyer). Inference stays local and fail closed until configured. |
| **Profile** | Under **User**: **Display Name** and **Change Password** as expandables (local auth). Profile no longer hosts Agents / Skills / Settings shortcuts. |
| **Settings** | Under **User**: **Theme** and **Font Size** side by side (~40% each) for everyone. Admins also get **Chat Agent** only (Name + Instructions + Save; default **Legal Assistant**) — Worker Agent card hidden. **Queue Worker Agent** / **Embedder Agent** model enable stays under **Administration → Models**. Legal Assistant chat model is the lawyer’s robot picker on LA (Admin-enabled Chat Agent models), not this chip. Rail user menu closes on outside click. |
| **Skills** | **System Tools** under **Administration** is a Tools-first catalog (On/Off, influence, **Revert to Default**). **Firm Skills** under **Administration → Skills**: Enable/Disable, View / Modify / Revert; seeded Donna-authored AU stubs — original text. Enabled firm skills help Legal Assistant; disabled stay out. **Administration → Debug** (peer of Skills) is for Admin troubleshooting of recent runs (plumbing stays Admin-only). **User Skills** under **User → Skills**: **Create New Skill**, **Inherit from firm**, **Import New Skill** (.md with a licence line). Common open licences import straight away; some Skills' terms of use need an Administrator's approval first, and some are never allowed. Local-only. There is no Agents admin door. |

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
