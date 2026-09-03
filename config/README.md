# Config templates

This directory holds **example** config only (`donna.yaml.example`).

Live instance files (`donna.yaml`, `compose.env`) belong in the sibling
runtime directory `../donna-run/config/` (override with `DONNA_RUN` or
`--config`). Installers copy the example there when missing and never
overwrite an existing file.

Do not commit real secrets into this repository.

Playbook YAML starters live in `playbooks/` (see that folder’s README).
