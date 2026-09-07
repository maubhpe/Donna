# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** Empty home greets **Hello, $user** (Display Name). New chat (keeps matter); **Library** Off/On (default Off — Off = chat + Matter files only; On = run may use Library + chat + Matter); Single/Team (Team = specialist steps; Single default); compose and **Send** to run on the open matter (playbooks included — no Approve & run / Cancel gate); **Promote** → scrub → one human Approve/Reject lands a firm-only Library copy with no Matter link / Matter metadata (User/Group — no partner theatre); matter vault uploads; citation pins; local model gateway; closed-tool quick actions. Product agent name in docs/UI copy: **Legal Assistant** (not “Chief of Staff”).
- **Matters:** client case vault (matter-scoped files); search, create, edit, delete; rail is collection buttons — expand for Title, Client, Description, vault Files, Created/uploaded outputs. Empty sections: None. Library is a separate firm shelf — not Matter-linked and not a second vault; open Libraries to browse firm copies. Open into Legal Assistant or Matter Home (Overview · Docs · Assistant · Runs).
- **Libraries:** firm shelf in a separate store (not a second matter vault); create/open libraries; direct upload into a Library (firm-only — no Matter link) or publish title/body text; browse/view/delete files inside; modify/delete a library. **Promote** still needs one human Approve/Reject and lands a firm-only copy with no Matter link / Matter metadata. Published items stay shelf-only (not silent firm RAG).
- **Workflows:** list and run published workflows on a matter. Playbooks start from Legal Assistant with **Send** (no second approve; not a second chat).
- **Review Tables:** denser layout — no three instructional copy walls. Pick matter file(s) or All Files; add/edit/delete columns (ad-hoc or skill-tied; columns collapsible), Save, then Run a cited review into an exportable grid that fills the remaining width beside **Export** / **Run Review**. File pick is for that run only.
- **Command Center:** admins only, under the **Administration** door — see how the firm is using Donna; usage, active matters, and who’s busy; local CSV only (no egress analytics SDK).
- **Administration:** separate expandable door at bottom left (above **User**), not in the primary lawyer nav (Legal Assistant / Matters / Libraries / Workflows / Review Tables + Recents/History). Holds: Model Providers, Object Storage (was Storage), Vector DB (was Knowledge), Users/Groups, Command Center, System Tools (was System Skills), Agents. Default role Lawyer. Inference task routes stay local and fail-closed; Security egress stays fail-closed.
- **Profile / User:** **Display Name** and **Change Password** are expandables under Profile. Profile no longer hosts Agents / Skills / Settings shortcuts. **Settings** = theme/font only; Privacy removed from the User menu. **User Skills** stay under **User → Skills** (Create New Skill / Import New Skill).
- **Skills / Tools:** **System Tools** (was System Skills) live under **Administration** — expand for contents; **Modify** / **Revert to Default** (not deletable). **User Skills** start empty under User → Skills; **Create New Skill** or **Import New Skill** (.md); **Modify** / **Delete** / **Revert** when a default exists. Per-owner user skills; local-only.
- **Recent Matters / Assistant History:** browser-local recents; conversation list and detail consume remaining width to the scrollbar; continue into Legal Assistant. History **Debug** (Off by default; `localStorage` `donna.assistantDebug`) shows journal Run / tool timeline; Off is queries + responses only. Legal Assistant hides completed Run chrome unless Debug is On; live Run progress still shows while running.

## Installer / API quick check

After instance settings exist:

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

Next.js UI defaults to loopback (see `apps/web-next`). Native listen defaults to `127.0.0.1` via `app.bind`.
