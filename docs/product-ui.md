# Product UI notes (operators)

Human-facing overview stays in the root [README](../README.md). Developer HTTP detail is in [api-surfaces.md](api-surfaces.md).

## Surfaces

- **Legal Assistant:** propose-plan or start a playbook (NDA / `/playbook`) → approve & run (or cancel) with a visible run journal for job-title steps; optional **Team** toggle (opt-in workforce; default single-agent) shows planner → specialist roles (Ingest / Research / Draft / Review / Playbook) in the journal with mid-run gates; mid-run gates for sensitive playbook steps; **Propose promote** → scrub preview → Approve & publish for User/Group (or Reject) before firm Libraries; matter vault uploads index locally (optional Docling when installed, else built-in parsers — no cloud OCR); answers can show citation pins to matter-file spans; local inference gateway picks models by task class and never defaults to a public cloud host; composer embeds upload, model, and send; matter vault chip shows the active matter; closed-tool quick actions only (no web search / fetch URL by default).
- **Matters:** search/create/edit/delete; primary open → Legal Assistant with matter chip. Matter Home surfaces: Overview · Docs · Assistant · Runs. Not chat-history-primary.
- **Libraries:** shared firm knowledge (legislation / forms / precedents) populated only via human-gated promote from a matter. Not a matter-vault browser; published items stay shelf-only (not silent firm RAG).
- **Workflows:** list and run published workflows on a matter. Playbooks are guided plans started from Legal Assistant (not a second chat).
- **Review Tables:** compare documents side by side; pull answers from many files into one exportable grid. Empty: start a review to line up the same questions across a set of documents.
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
