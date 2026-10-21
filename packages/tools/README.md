# packages/tools

System Tool disk packs for Administration → System Tools.

- Python package: `donna_tools`
- Packs: `donna_tools/packs/*/SKILL.md` (closed + Admin-gated egress tools)
- Firm Skills live under `packages/skills/firm-skills/` (firm-*) and load via `packages/skills` (`donna_skills`)

Config: `paths.tools` (default `./packages/tools/donna_tools/packs`). Loader walks both `paths.skills` and `paths.tools`.
