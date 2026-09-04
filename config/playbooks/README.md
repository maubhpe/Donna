# Playbooks (Phase 5)

YAML playbook definitions for Legal Assistant. Each file is a **playbook-vs-contract**
workflow with issues / positions / fallback / redline / memo outputs — not three
`task_class` labels.

- Loaded by the API at runtime from this directory (and any
  `paths.playbooks` override in `donna.yaml`), then packaged
  `apps/api/donna_api/playbook_defs/`.
- Starting a playbook creates a **journal run** in `planned` status;
  LA shows Plan → Approve & run → progress → step cards.
- Pipeline: retrieve → classify → extract → redline → compile memo → challenger → lawyer approve.
- Gates (`after: extract`) pause mid-run until approved again.
- Matter-scoped only. No silent promote-to-library. No cloud. No secrets.

Start set: `nda.yaml`, `msa.yaml`, `dpa.yaml` (templates only — not legal advice / not AGPL).
