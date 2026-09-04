# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** New chat (keeps matter); Library Off/On (default Off); Single/Team (**Single** default). With **Team** on, Legal Assistant can run specialists in parallel waves; a challenger can push back on drafts before you accept; you see live worker/job cards as work progresses; chat stays through Legal Assistant / Chief of Staff only (not a second chat with specialists). Propose-plan or playbook (**NDA** / **MSA** / **DPA**) → Approve & run / Cancel (no tools before you approve); after approve, a multi-step closed-tool loop can search matter files, read, and draft with citations in one durable local run; playbooks produce an issues list, counsel memo, and Word redline (track-changes-style inserts/deletes) on the matter — no automatic promote to Libraries; **Promote** → scrub → one human Approve/Reject when you choose (User/Group — no partner theatre); matter vault uploads; citation pins; local model gateway; closed-tool quick actions.
- **Matters:** search, create, edit, delete; open into Legal Assistant or Matter Home (Docs · Assistant · Review · Artifacts · Runs · Memory). Open a matter and browse files, chat, reviews, deliverables, and run history in one place. Short empty copy only — not a how-to wall.
- **Libraries:** shared firm knowledge (legislation / forms / precedents) populated only via human-gated promote from a matter. Not a matter-vault browser; after human Approve, items are chunk-indexed for Libraries RAG when Library is on (vault-only when off).
- **Workflows:** list and run published workflows on a matter. Playbooks (**NDA**, **MSA**, **DPA**) are guided plans started from Legal Assistant (not a second chat, not Workflows) — issues list, counsel memo, Word redline; no auto-promote to Libraries.
- **Review Tables:** pull answers from many files into one grid; cells show real extracted answers or clear “not found”, with citations you can verify; export Excel. Empty: start a review to line up the same questions across a set of documents.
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
