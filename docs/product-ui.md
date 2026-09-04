# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** New chat (keeps matter); Library Off/On (default Off); Single/Team (**Single** default). With **Library** on, Donna can search firm knowledge from Libraries; with it off, search stays on the matter vault. With **Team** on, Legal Assistant can run specialists in parallel waves; a challenger can push back on drafts before you accept; you see live worker/job cards as work progresses; chat stays through Legal Assistant / Chief of Staff only (not a second chat with specialists). Propose-plan or playbook (**NDA** / **MSA** / **DPA**) → Approve & run / Cancel (no tools before you approve); after approve, Donna can search matter files, read, and draft with citations in one local run; playbooks produce an issues list, counsel memo, and Word redline (track-changes-style inserts/deletes) on the matter — no automatic promote to Libraries; **Promote** → one human Approve/Reject when you choose (User/Group — no partner theatre); matter vault uploads; citation pins.
- **Matters:** search, create, edit, delete; open into Legal Assistant or Matter Home (Docs · Assistant · Review · Artifacts · Runs · Memory). Open a matter and browse files, chat, reviews, deliverables, run history, and Memory in one place. Short empty copy only — not a how-to wall.
- **Memory:** Donna remembers useful context for your work (local). Standing notes for you, a matter, or the firm apply on the next Assistant run without re-pasting — not training the model.
- **Libraries:** shared firm knowledge (legislation / forms / precedents) populated only via human-gated promote from a matter. Not a matter-vault browser. When **Library** is on in Assistant or Word, Donna can search that firm knowledge; when off, search stays on the matter vault. Promote still needs a human Approve.
- **Workflows:** list and run published workflows on a matter. Playbooks (**NDA**, **MSA**, **DPA**) are guided plans started from Legal Assistant (not a second chat, not Workflows) — issues list, counsel memo, Word redline; no auto-promote to Libraries.
- **Review Tables:** pull answers from many files into one grid; cells show real extracted answers or clear “not found”, with citations you can verify; export Excel. Empty: start a review to line up the same questions across a set of documents.
- **Word:** local Word add-in / pane for insert and cite (no M365 cloud). Sign in on this machine, pick a matter, ask Donna with the open document as context, then insert the answer or citations into Word — same matter work as the web app, not a second cloud product.
- **Command Center:** admins only — see how the firm is using Donna; usage, active matters, and who’s busy; local CSV only (no egress analytics SDK).
- **Administration:** Model Providers, Storage, Knowledge cards; users and groups (default role Lawyer). Inference task routes stay local and fail-closed; Security egress stays fail-closed.
- **Recent Matters / Assistant History:** browser-local recents; conversation list with continue into Legal Assistant.

## Installer / API quick check

After instance settings exist:

```bash
# see docs/install-ubuntu.md for PYTHONPATH and config path
python -m donna_api
curl -sS http://127.0.0.1:8080/health
```

Next.js UI defaults to loopback (see `apps/web-next`). Native listen defaults to `127.0.0.1` via `app.bind`.
