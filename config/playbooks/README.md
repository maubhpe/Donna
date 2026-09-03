# Playbooks (cw-4)

YAML playbook definitions for Legal Assistant. Each file is a structured
multi-step legal workflow with **job-title** steps (Research / Review / Draft),
not bot names.

- Loaded by the API at runtime from this directory (and any
  `paths.playbooks` override in `donna.yaml`).
- Starting a playbook creates a **journal run** in `planned` status;
  LA shows Plan → Approve & run → progress → step cards.
- Steps with `gate: true` pause mid-run (`awaiting_human`) until approved again.
- Matter-scoped only. No silent promote-to-library. No cloud. No secrets.

Starter: `nda.yaml` — NDA-style template (not legal advice / not AGPL paste).
