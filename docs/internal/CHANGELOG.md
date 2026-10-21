# Donna changelog

Audience: System Admin and Admin.

Donna's version number lives in [`VERSION`](VERSION) and has three parts, `a.b.c`. A normal cut bumps the last part (0.5.0 → 0.5.1). The middle part goes up only when a cut overhauls an entire menu or surface (0.5.3 → 0.6.0). Each landed cut gets one entry at the top of this file, with its cut name and tip, even if it spans several commits or PRs. How to bump is in [TEAM.md → Versioning](TEAM.md#versioning).

This file is also the cut log: cuts from before numbered versions are listed at the bottom under [Earlier cuts](#earlier-cuts-before-040).

## 0.5.9 (2026-10-21)

Cut: WEB FOLDER (branch `web-folder`). Audience: System Admin.

- **One web folder.** The web app moved from `apps/web-next` to `apps/web`. The Office add-in moved from `apps/office` to `apps/web/office`, and the Word add-in from `apps/word-addin` to `apps/web/word-addin`. The Docker images and Compose files already use the new folders, so a Docker install needs nothing new.
- **Old Python web screen removed.** The legacy Python web screen (started with `python3 -m donna_web`) is gone. The Next.js app is the only web app.
- **Starting the web app on a native install.** From `apps/web`, run `npm ci`, then `npm run build`, then `npm run start`. It takes its host and port from the same config as the API (`app.bind` and `app.web_port`; `PORT` is also accepted), defaulting to `127.0.0.1:3000`. Export `DONNA_CONFIG` as for the API, and have Python 3 with PyYAML installed (the API already needs it). See [install-ubuntu.md](../install-ubuntu.md).
- **Word add-in files.** The static manifest and `sideload.ps1` are now in `apps/web/office`; the sideload catalog folder is `apps/web/office/catalog`.

## 0.5.8 (2026-10-21)

Cut: REPO-TIDY (branch `repo-tidy`). Audience: System Admin.

- **Firm Skills folder moved.** The Firm Skills packs now live in `packages/skills/firm-skills` instead of the `skills` folder at the top of the repo. The Docker images, Compose file and example config point at the new folder.
- **Existing installs keep working.** If your config or environment still sets the old `./skills` path (the default before 0.5.8), Donna reads the new folder instead. Any Skill packs you added to the old folder by hand still load after the new folder's packs. A custom path you set yourself is used as given.
- **Leaner repo.** The test suite and the `eval` folder are no longer in the repo; the team keeps the tests separately. Nothing changes for running Donna.
- **Docs moved.** The Workflows canvas note moved from `docs/specs` to `docs/internal`.

## 0.5.7 (2026-10-21)

Cut: LA-TOPBAR-RESTORE (branch `la-topbar-restore`). Audience: User.

- **Matter picker and New chat are back at the top.** In the Legal Assistant, the **Matter** picker and **New chat** sit in the bar at the top of the pane again, not in the composer.
- **Quotes must point to a real passage.** A quote now counts as Research reading the files only when it points to a real passage in a Matter File or a Library file. If it doesn't, the Research line says "Couldn't quote a source: the passage wasn't found in the Matter Files." and the heading reads "finished with problems".
- **Fixed: no extra chips after a pick.** Extra copies of the **Prompts**, **Playbook** or **Workflow** buttons, such as a second "Read/Show Matter Files" or "Playbook" button, no longer appear on the chip row after you pick from those menus.
- **The composer starts with its chips.** The composer's own row holds the five chips, in this order: **Prompts**, **Playbook**, **Workflow**, **Use Library**, **Fill PDF Form**.

## 0.5.6 (2026-10-19)

Cut: WORKFLOW REPLY WORDING (branch `workflow-reply-wording`). Audience: User.

- **Honest Research line.** A Research stage now says it searched or read the files only when that actually worked: "Searched the Matter Files.", "Read the Matter Files." or "Searched and read the Matter Files." If it only listed them, it says so, for example "Listed 3 Matter Files but didn't search them."
- **Says what went wrong.** When a step didn't work, the line says so plainly, for example "Couldn't search the Matter Files: it is turned off for this stage." or "Couldn't search: web access is off."
- **Honest heading.** A workflow run now reads "completed" only when every stage did what was asked. It reads "finished with problems" if a stage didn't finish, a Skill or Tool you picked was turned off, a line says "Couldn't …", Research only listed the files, or Draft or Produce saved no file. This is the same for the **Workflow** chip and **Run** on the Workflows screen.
- **Fallback list.** If Donna can't show the usual reply, you see a short list instead, with "— done" or "— didn't finish" after each stage.
- **Testing note.** This was tested with a stand-in model only; no run on a live model has been verified yet.

## 0.5.5 (2026-10-19)

Cut: WORKFLOW STAGE INSTRUCTIONS (branch `workflow-stage-run`). Audience: User.

- **Research, Draft and Produce now do the work.** These stages run on your local model and follow the stage's **Instructions (ad-hoc)** and any Tool or Skill picked on that stage. This works whether you start the workflow from the Assistant or from the Workflows screen.
- **Research stays inside Donna and only reads.** It reads the Matter Files and the Libraries you chose under **Use Library**, and never saves a file. Research only finds Library files that are on the shelf: files uploaded straight to a Library, and files promoted from a Matter once that promotion is approved. It doesn't use the web unless an Administrator has turned web access on. If it asks for the web while it's off, the reply says it used only the Matter Files and chosen Libraries.
- **Only Draft and Produce save files.** Their files land in **Matter Outputs**. Library files are never changed.
- **Plain run reply.** Starting a workflow from the **Workflow** chip or with **Run** on the Workflows screen gives one plain line per stage, with download chips for any saved files. Run on the Workflows screen uses the Matter Files only, since that screen has no Library picker.
- **Says so when it can't.** With no model set up, the stage says "No model is set up to run this stage. Ask an Admin to choose one under Administration → Models." and saves nothing. If the model can't be reached, the stage says it did not run.
- **Clearer reasons and fixes.** The Workflows screen **Run** now shows the same reply and download chips as the Workflow chip, without the internal run number. When Draft or Produce saves nothing, the line says why, for example "No file was saved because the model only answered in text and did not use any tool." If Research didn't look at the files, it says "It answered without searching the Matter Files". If a stage stops partway, the line lists what it saved first: "Saved to Matter Outputs before it stopped: <files>." Research is read-only even if a save tool is picked on it: "Research only reads, so it did not save a file. Use a Draft or Produce stage to save one."
- **Unchanged.** **Review** stages still ask their instructions of the Matter Files. **Ingest** (file intake) still just keeps its instructions as a note.
- **Testing note.** This was tested with a stand-in model only; no run on a live model has been verified yet.

## 0.5.4 (2026-10-19)

Cut: WORKFLOWS UPLIFT (branch `workflows-uplift`). Audience: User.

- **One look for Workflows.** The Density and New Style buttons are gone; the canvas has one look.
- **Clear empty pane.** With no workflow selected, the right pane reads "Create, Select, or Delete a Workflow".
- **Delete a workflow.** **Delete** asks "Delete <name>? This cannot be undone." with the same in-app tile as Matters, Libraries and Review Tables. If it fails you see why, or "Could not delete this workflow".
- **Stage instructions.** Each stage tile shows its name and **Remove**, then **Instructions (ad-hoc)**, then the Tools and Skills picker. On a **Review** stage, the instructions become the question asked of the Matter Files, and each answer comes back with its quote and where it was found. Instructions on an **Ingest** (file intake) stage are kept as a note and don't change how files are added. On **Research**, **Draft** and **Produce** stages they are also kept as a note and don't change what the stage does. Stages have no Library button.
- **Start a workflow from the Assistant.** A new **Workflow** chip lists your saved workflows, or "No saved workflows yet". Picking one puts "Run the <name> Workflow for this matter" in the box; nothing runs until you press **Send**. The reply lists each stage as done, skipped or not allowed.
- **Composer rows.** The **Matter** picker and **New chat** sit on the top row. The chips sit below, in this order: **Prompts**, **Playbook**, **Workflow**, **Use Library**, **Fill PDF Form**. The product rules now list these five chips.

## 0.5.3 (2026-10-19)

Cut: REVIEW-TABLES UPLIFT (branch `review-tables-uplift`). Audience: User.

- **Cleaner table list.** Review Tables tiles show just the table name.
- **Delete a table.** A **Delete** button sits next to **Export** and **Run review**. It asks "Delete <name>? This cannot be undone." with the same in-app tile as Matters and Libraries. If it fails you see why, or "Could not delete this table".
- **Simpler Matter Files.** Picking files is now just a list of checkboxes. The per-file Library compare picker is gone.
- **Three starting columns.** A new table starts with **Extract**, **Risk** and **Library Compare**. Library Compare asks Donna to "Highlight challenges in the matter file considering the selected Library" and uses no Skill.
- **Each column picks its own Libraries.** Every column has a **Library** button: **Library: None** (the default), **Library: All**, or **Some**, which opens a checklist and then shows the names you picked. Each column reads only its own Libraries when the review runs. Cells checked against a Library say whether it agrees, challenges or negates the Matter File, with quotes and places from both, and the run note says how many cells were checked against a Library.
- **One Library checklist.** The Assistant's **Use Library** menu now uses the same checklist, and shows "No Libraries yet" when the firm has none.
- **Old compare rows.** Compare rows made the old per-file way are hidden, and they are cleared the next time you run that table.
- **Library Compare uses your local model.** A column with Libraries is answered by the local model from the column's instruction and the selected Library content. A finding is shown only when both its quotes, one from the Matter File and one from the Library, are found word for word; otherwise the cell just says not found. The model's own explanation isn't shown, so a cell is the verdict (agree, challenge or negate) plus the two checked quotes and where they are. Cites show the page or slide when the file has one.
- **Plain notes when the model can't help.** If no model is set up, Donna matches by shared wording, under the same both-quotes rule, and the cell says "Matched by shared wording; no model was available for this column." If the model can't be reached: "Matched by shared wording; the model could not be reached for this column." If its answer can't be matched to the sources, the cell just says not found.
- **Licence rule for Skills.** Imported Skills now follow the same licence rule as all other code, instead of being limited to MIT, Apache and BSD. MIT, Apache-2.0, BSD (including 0BSD), Boost and unchanged LGPL import straight away. AGPL is always refused. GPL, changed LGPL, MPL, EPL, BSD-4-Clause, SSPL-class (including Business Source, Elastic and Commons Clause), proprietary and unknown or missing licences are refused until an Admin approves that Skill. LGPL counts as unchanged only when the Skill says `license_modified: false`. A User sees only "Its terms of use need an Administrator's approval first."
- **Admin: approving a Skill.** Add `skill id|licence|modified` to the `skills.licence_approvals` setting. If any of the three changes, approve it again. Old entries with only a Skill id no longer approve anything, so re-add them in the new form.

## 0.5.2 (2026-10-19)

Cut: PCAI-REMOVE (branch `pcai-remove`). Audience: Admin.

- **PCAI and Helm are removed.** Donna no longer ships the HPE PCAI install recipe or the Helm chart, and their install page is gone.
- **Two supported installs.** Docker is the main install and Linux native (Ubuntu/Debian) is the second. Those are the only two supported ways to install Donna.
- **Image tag setting renamed.** The setting that picks the Docker image tag is now `APP__IMAGE_TAG` (it was `PCAI__IMAGE_TAG`). If you leave it unset, images are tagged with Donna's version.
- **Upgrade note.** If you pinned `pcai.image_tag` in a live config, set `app.image_tag` instead. Old `pcai:` blocks are ignored, so an existing config still loads; you can delete the block when convenient.
- **Fixed: Docker install and update no longer stop silently.** If your config has no image tag, `install-docker.sh` and `update-docker.sh` now carry on and tag images with Donna's version, instead of quitting with no message. If a step does fail, the script now says which line it stopped at. If the config leaves out the bind address or the web or API port, the scripts use the usual defaults (the same ones Docker uses).

## 0.5.1 (2026-10-19)

Cut: DOCS-CONSOLIDATE (branch `docs-consolidate`). Audience: Admin. Docs only; nothing in the app changes.

- **Each rule has one home.** The team docs were tidied so that every rule is written down in exactly one place, and other pages link to it instead of repeating it.
- **New product rules page.** [`product-rules.md`](product-rules.md) now holds the product rules: roles and who sees what, the visible composer buttons, the screens, what is always on, what an Admin must turn on, hard stops, licences, and the checks a cut is reviewed against.
- **Command Center wording relaxed.** It is described simply as the Admin page that shows how the firm is using Donna. For now it shows usage.
- **Team process page is shorter.** [`TEAM.md`](TEAM.md) now covers only how the team works. The working rules that used to sit in an older instructions file moved into it.
- **Names and definitions in one table.** The list of names to use and words to avoid is now a "Don't say" column in [`definitions.md`](definitions.md). The separate naming page is gone.
- **One history file.** The log of past cuts moved into this changelog. The separate descriptions page is gone.
- **Old pages archived.** The old upgrade instructions, the tip status page, a one-off fix note and an old memory snapshot moved to `docs/archive/`. The rule to update the tip status page after every cut is dropped; this changelog does that job.
- **Versioning is now a.b.c.** Normal cuts bump the last number; the middle number goes up only for a cut that overhauls an entire menu or surface.

## 0.5.0 (2026-10-19)

Cut: DELETE-FIX (`cda9c56`, changelog `9ba0d1b`). Audience: User and Admin.

- **Deleting a Matter works.** Choose **Delete** from a Matter's menu on the Matters list and confirm. The Matter is removed along with its files, history and Memory. Before this, it showed "Internal Server Error" and nothing was deleted.
- **Deleting a Library works.** Click **Delete library** and confirm. The Library and everything in it are removed. Any Matter that was using it simply stops using it, and that Matter's own files aren't touched.
- **One confirmation for both.** Library delete now asks with the same in-app tile as Matter delete, "Delete <name>? This cannot be undone", with **Delete** and **Cancel** buttons, instead of the browser's pop-up.

### Also landed at 0.5.0: team handoffs (no version change)

Cut: COMMS-DIRECT (`afa0c85`). Audience: the Donna team. Team process only; nothing in the app changed, so the version stayed at 0.5.0.

- **Handoffs go by direct message.** Work passes from CoS to PM to each specialist by direct message, and reports come back the same way.
- **The channel is a log.** The Project Donna channel is a record only. No bot acts on a post there.
- **Silent specialists get one nudge.** PM re-pings a silent specialist once by direct message, then tells CoS.

## 0.4.0 (2026-10-19)

Cut: VERSION-SYNC (`c68cca2`, changelog `d4b3359`). Audience: System Admin.

First numbered release. Everything on `main` up to and including this cut ships as 0.4.0.

- **One version number.** Donna's version is kept in one file, `docs/internal/VERSION`. Every place that shows a version now reads 0.4.0: the Docker image tags, the Helm chart, the example config, the web app, the api and web services, and the Office and Word add-ins.
- **Fresh installs are tagged 0.4.0.** A new Docker install with no overrides tags the web, api and worker images as 0.4.0.
- **Installs stop on a mismatch.** The install and update scripts check that every version spot agrees before they build anything, and stop if one doesn't.
- **Existing installs keep their tag.** An existing `donna.yaml` keeps its own image tag (for example 0.3.0). The installer prints a note when that tag differs from the current version, and nothing is changed for you.
- **Architecture doc.** It now describes the containers Donna actually runs, the model server on the host, and the trust zones, and it points to the version file instead of naming a number.

## Earlier cuts (before 0.4.0)

Locked Descriptions for cuts that landed before numbered versions, moved here from the old descriptions log. Kept as written at the time (file names mentioned may since have moved to `docs/archive/` or been merged).

| date | tip | Audience | Description | Done-when | Out of scope |
|------|-----|----------|-------------|-----------|--------------|
| 2026-09-18 | `f820cfc` | — (standards) | STD-AUD Description: TEAM requires locked Description shape (Audience / Description / Done-when / Out of scope) before each cut. | (1) Shape fields present in TEAM; (2) plain-English Description rule bans system internals; (3) example Audience is `User:`. | Definitions / Naming / Reuse catalogs; CLEANUP-3 §0 |
| 2026-09-18 | `63fb171` | `Admin:` | TIDY-2 Vocabulary: seed definitions/naming; scrub product-ui LA to Matter Files / “added to this Matter” / quote location; scrapped role title → Admin/System Admin; vault/bucket/pin/span/RAG stay Admin/System-only. | (1) definitions.md seeded; (2) naming.md forbids the scrapped role title + User-facing vault/pin/span/RAG; (3) product-ui LA aligned with TIDY-1 README; (4) descriptions.md row; (5) scrapped role title gone from docs touched. | Op Rules + Clean/Prune; CP-PACK; mass API rename |
| 2026-09-18 | `f044d89` | `Admin:` | OP-RULES + Clean/Prune: live Operating rules, Clean/Prune, and Hard stops in upgrade-instructions; phases 1–8 remain archive; TEAM pointer to live Op Rules. | (1) Operating rules (live) + Clean/Prune + Hard stops present; (2) no live phase-gate / §0 in that section; (3) TEAM points at upgrade-instructions. | CP-PACK; mass renames; phase body rewrite; User UI |
| 2026-09-18 | `c065ddd` | `Admin:` | CP-PACK: System Tools under `packages/tools/donna_tools/packs/`; firm Skills under `skills/` + `packages/skills`; TEAM/living docs path pointers; no User README System Tool ids. | (1) root skills/ no longer mixes System Tools; (2) Admin System Tools + Skills still load; (3) TEAM/living docs point at new layout. | TIDY-3; User UI copy; new tools; TOOLS-UX behavior |
| 2026-09-18 | `b566628` | `User:` | TIDY-3: Matters / Libraries / Matter Docs show human file type · size (not raw MIME); Locator / Assistant place uses filename · Page/Section/Slide/Library — no File/Library/Thread IDs with Debug Off. | (1) lists show type · size; (2) place has no File/Library/Thread IDs Debug Off; (3) Reviewer PASS. | Debug On; Admin Debug; LA PDF inspect rewrite; full app-wide ID purge |
| 2026-09-18 | `73b1c86` | `User:` | RT Matter-primary Compare: Matter Files as the set; source row + ≤1 Library-compare; column actions = Skills/instruction only; Compare Skill agree/challenge/negate with quotes+places; no-cite marked; Export → Matter Outputs; docs scrub Tools/correlate. | (1) docs match 1 source + ≤1 compare; (2) no System Tool names on User binds in README/product-ui; (3) Export → Matter Outputs stated. | many Library compares; equal-weight dual enrich; Tabular Review rail; cite-complete Export gate |
| 2026-09-24 | `b023376` | `User:` | LA tools-then-answer: chat shows answer **prose only** (no citation/stub chips / empty stubs as the reply); `docs/2-turn-fix.md` (now `docs/archive/2-turn-fix.md`) lists the four code paths. | (1) turn-2 prose visible; (2) no cite chips as LA reply; (3) no empty stub bubbles as answer; (4) `docs/2-turn-fix.md` landed. | Review Tables / History cite Sheets; Worker/queue; model tuning |
| 2026-09-24 | `2448602` | `User:` / `Admin:` | UI chrome: the four composer chips now listed in [product-rules.md](product-rules.md#composer-chips); Playbook inserts; Prompts Read/Show + Draft New; Settings Chat Agent only; Admin Models leads Chat Agent / Queue Worker Agent / Embedder Agent. | (1) docs match four chips; (2) no visible Preview/Workflow chip promises; (3) Settings/Models labels match. | Reintroducing Workflow chip; backend Fill/Preview/Library/Playbook behavior |
