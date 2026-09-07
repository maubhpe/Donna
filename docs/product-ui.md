# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** New chat (keeps matter); **Library** Off/On (default Off — Off = chat + Matter files only; On = run may use Library + chat + Matter); Single/Team (Team = specialist steps; Single default); compose and **Send** to run on the open matter (playbooks included — no Approve & run / Cancel gate); **Promote** → scrub → one human Approve/Reject lands a firm-only Library copy with no Matter link / Matter metadata (User/Group — no partner theatre); matter vault uploads; citation pins; local model gateway; closed-tool quick actions.
- **Matters:** client case vault (matter-scoped files); search, create, edit, delete; rail is collection buttons — expand for Title, Client, Description, vault Files, Created/uploaded outputs. Empty sections: None. Library is a separate firm shelf — not Matter-linked and not a second vault; open Libraries to browse firm copies. Open into Legal Assistant or Matter Home (Overview · Docs · Assistant · Runs).
- **Libraries:** firm shelf in a separate store (not a second matter vault); create/open libraries; direct upload into a Library (firm-only — no Matter link) or publish title/body text; browse/view/delete files inside; modify/delete a library. **Promote** still needs one human Approve/Reject and lands a firm-only copy with no Matter link / Matter metadata. Published items stay shelf-only (not silent firm RAG).
- **Workflows:** list and run published workflows on a matter. Playbooks start from Legal Assistant with **Send** (no second approve; not a second chat).
- **Review Tables:** pick matter file(s) or All Files; add/edit/delete columns (ad-hoc or skill-tied), Save, then Run a cited review into an exportable grid. File pick is for that run only. Empty: start a review to line up the same questions across a set of documents.
- **Command Center:** admins only — see how the firm is using Donna; usage, active matters, and who’s busy; local CSV only (no egress analytics SDK).
- **Administration:** Model Providers, Storage, Knowledge cards; users and groups (default role Lawyer). Inference task routes stay local and fail-closed; Security egress stays fail-closed.
- **Skills:** under Settings — **System Skills** expand for contents; **Modify** / **Revert to Default** (not deletable). **User Skills** start empty; **Create New Skill** or **Import New Skill** (.md); **Modify** / **Delete** / **Revert** when a default exists. Per-owner user skills; local-only.
- **Recent Matters / Assistant History:** browser-local recents; conversation list with continue into Legal Assistant. History **Debug** (Off by default; `localStorage` `donna.assistantDebug`) shows journal Run / tool timeline; Off is queries + responses only. Legal Assistant hides completed Run chrome unless Debug is On; live Run progress still shows while running.

## Installer / API quick check

After instance settings exist:

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

Next.js UI defaults to loopback (see `apps/web-next`). Native listen defaults to `127.0.0.1` via `app.bind`.
