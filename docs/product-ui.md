# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** Empty home greets **Hello, $user** (Display Name). New chat (keeps matter). Matter files always available on the open matter. Matter-bar **Library** multi-select (None / All / per-shelf checkboxes): labels **Library: None** / **Library: (n)** / **Library: All**; all files from every selected library enrich the run; selection on the control only (no status line under chips). No Team/Single toggle — user talks only to Legal Assistant; runs always Single. Composer visible chips: **Prompts** / **Playbook** / **Workflow** (≤4). **Cite** and **Libraries** (plus Draft, Promote, Matter files) live under **Prompts**. **Playbook** and **Workflow** are their own controls. Model picker = **robot** icon beside **(+)** (not full-width). **Send** runs on the open matter (no Approve & run / Cancel gate). **(+)** upload → scrollable assistant messages (uploaded → ingested into matter RAG); sticky upload footer removed. Office produce (DOCX / XLSX / PPTX) for Draft / form-fill / produce asks; **filename download chip** on the assistant reply. **Promote** → scrub → one human Approve/Reject lands a firm-only Library copy with no Matter link / Matter metadata. Answers as GFM markdown; **citation chips** open a right Sheet. Default system instructions: Legal Assistant = Chief of Staff; Legal Worker = Specialist (never faces the user). Product UI label remains **Legal Assistant**.
- **Matters:** client case vault (matter-scoped files); search, create, edit, delete; rail is collection buttons — expand for Title, Client, Description, vault Files, Created/uploaded outputs. Empty sections: None. Library is a separate firm shelf — not Matter-linked and not a second vault; open Libraries to browse firm copies. Open into Legal Assistant or Matter Home (Overview · Docs · Assistant · Runs).
- **Libraries:** firm shelf in a separate store (not a second matter vault); create/open libraries; **files only** — Choose files (one/many) then Upload (no publish-text path or store blurbs); full scrollable file list; view/delete files; modify/delete a library. **Promote** still needs one human Approve/Reject and lands a firm-only copy with no Matter link / Matter metadata. Shelf items stay shelf-only (not silent firm RAG).
- **Workflows:** LangFlow-style visual canvas (`@xyflow/react`, MIT) to **edit**, **save**, and **run** workflows on a matter (node/edge graph; skill and step tiles). Density + New Style controls; **no menu blurbs** or instructional fluff. Legal Assistant **Workflow** chip starts a saved workflow on the open matter. Playbooks still start from Legal Assistant with **Send** (no second approve; not a second chat).
- **Review Tables:** denser layout — no three instructional copy walls. Pick **one primary** matter file (required) and optional **correlate / intersect** files to enrich answers (not all-columns × every file). Columns: add/edit/delete; each action dropdown lists enabled closed **Tools** and enabled firm/user **Skills**. Save, then Run a cited review into an exportable grid beside **Export** / **Run Review**.
- **Command Center:** admins only, under the **Administration** door — see how the firm is using Donna; usage, active matters, and who’s busy; local CSV only (no egress analytics SDK).
- **Administration:** separate expandable door at bottom left (above **User**), not in the primary lawyer nav (Legal Assistant / Matters / Libraries / Workflows / Review Tables + Recents/History). Holds: Model Providers, **Models**, Object Storage (was Storage), Vector DB (was Knowledge), Users/Groups, Command Center, System Tools (was System Skills), **Skills** (firm catalog — separate from System Tools). Agents admin door removed (AM3) — Legal Assistant + Legal Worker name/instructions chips live under **User → Settings** (admins). **Model Providers** (admin-only): name/URL/key, Test, optional Bind Legal Assistant — no chat/embed dropdowns; discover registers every listed model for later assign. **Models** (admin-only): assign Assistant / Worker / Embedder models per provider (sliders auto-save; none on by default). Legal Assistant robot picker lists Assistant-enabled models as `Provider Name - Model`. Default role Lawyer. Inference task routes stay local and fail-closed; Security egress stays fail-closed.
- **Profile / User:** **Display Name** and **Change Password** are expandables under Profile. Profile no longer hosts Agents / Skills / Settings shortcuts. **Settings** = theme/font; admins also get Legal Assistant + Legal Worker chips (Name + Instructions + Save; model assignment is Admin → Models). Privacy removed from the User menu. **User Skills** stay under **User → Skills** (Create New Skill / Inherit from firm / Import New Skill).
- **Skills / Tools:** **System Tools** live under **Administration** — expand for contents; **Modify** / **Revert to Default** (not deletable). **Firm Skills** (Administration → **Skills**): expandable catalog; **Enable/Disable** (persist); **View** / **Modify** / **Revert to Default**; Donna-authored AU stubs — original text only. Enabled firm skills inject into Legal Assistant; disabled stay out. Firm skill edits / toggles are admin-only. **User Skills** under User → Skills: **Create New Skill**, **Inherit from firm**, **Import New Skill** (.md; SPDX **MIT** / **Apache-2.0** / **BSD** required — missing/unknown/AGPL rejected). Local-only.
- **Recent Matters / Assistant History:** browser-local recents; conversation list and detail consume remaining width to the scrollbar; continue into Legal Assistant. History **Debug** (Off by default; `localStorage` `donna.assistantDebug`) shows journal Run / tool timeline; Off is queries + responses only. Legal Assistant hides completed Run chrome unless Debug is On; live Run progress still shows while running.


## Visual (V1)

- **Foundation:** Design tokens, refined controls, and lucide icons on the shell and lawyer nav. Primary nav stays lawyer-only; Administration is a separate bottom door.
- **Canvas:** Soft continuous layout on Legal Assistant, Matters, Libraries, Workflows, and Review Tables — less blocky panes; shared field/button/card language.
- **Lists:** Matter/Library/Review Tables/Assistant History lists refresh in place on the lawyer surfaces (no full-page reload for those reads).
- **Citations / canvas:** Assistant and History replies sit on the continuous canvas as readable markdown (including headings, prose, lists) — **no bubble** around ordinary agent text. Tables, code fences, and citation-like blocks use contained expanding surfaces that fit the pane (wrap/scroll/truncate; no spill past the right edge). Citation chips open a right-hand panel with the snippet and location on the matter file.
- **Motion:** Light CSS motion for rail collapse, admin/user open, and pane/Sheet enter. Honors reduced-motion. No heavy animation library required for V1.
- **Gates held:** Composer still ≤4 visible action chips in the input (Prompts / Playbook / Workflow); Administration items stay out of primary lawyer nav.

## Installer / API quick check

After instance settings exist:

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

Next.js UI defaults to loopback (see `apps/web-next`). Native listen defaults to `127.0.0.1` via `app.bind`.
