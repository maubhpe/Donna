# Donna team process

Team process only. Product rules, roles, licences and Reviewer checks live in [product-rules.md](product-rules.md).
CoS reads this before delegating. Specialists obey it; they do not rewrite it.

## Planes

- **Workbench:** Shared GrokBot team box only. Absolute repo path: `/workspace/repos/Donna` (clone of `maubhpe/Donna`, internet, Docker). All Donna code and docs commits happen here, with no Shell `machineId`.
- **GitHub:** `maubhpe/Donna`. CoS is the only writer.
- **Personal / registered user machines:** not a team plane. Do not `ListMachines`, do not Shell with `machineId`, and do not hop to personal hosts for Donna repo work. If `/workspace/repos/Donna` is missing, stop and ask CoS / the user — do not search other machines.

## Data that must not leave

Workbench holds the repo and `.donna-team/` only.

Do not read, list, log, or send:

- parent of the repo, `$HOME`, browser profiles, mail, SSH, cookies
- hostname, machine-id, MAC, local OS usernames
- emails other than the GitHub identity used to commit on this repo
- unrelated files that are not Donna

If a tool returns that data: discard it. Do not paste it into chat or an outbound request.

Public web is allowed for published sources. Do not upload local files to the public web.

## Git

- CoS is the only GitHub writer (`origin/main` and any other remote ref).
- Developer and Documenter commit on the workbench. They do not `git push`.
- Reviewer reviews the workbench tree **before** CoS pushes. No GitHub-PR review loop.
- Runtime / personal checkouts (if any) are pull-only. No Donna commits there; they are not the workbench.
- User local work: branch `mauro/<short-name>` off current `main`, commit locally, do not push. Hand the branch to the workbench as a bundle/patch or by asking CoS to take the files. Then Reviewer → CoS push `main`.
- After push: user and runtime checkouts `git pull` on `main`.

## Versioning

- Donna's version is `a.b.c`. The single source is `docs/internal/VERSION`. Nothing else is edited by hand.
- A normal cut bumps the patch, `c` (0.5.0 → 0.5.1).
- The minor, `b`, bumps only when a cut overhauls an entire menu or surface (0.5.3 → 0.6.0). The patch resets to 0.
- One cut can contain several commits or PRs; it is still one bump. CoS bumps when the cut lands on `main`.
- To bump: edit `docs/internal/VERSION`, run `python3 deploy/version_sync.py --write`, then `python3 deploy/version_sync.py` to confirm every spot agrees.
- Documenter adds the new entry at the top of `docs/internal/CHANGELOG.md` in the same cut: version, date, the cut's locked Description, and what a System Admin or Admin can now do.
- Past releases are not tagged in git.
- A hotfix to the latest release's install/update scripts may land as a Fixed line under that release, with no version bump.
- Routing: PM runs only big new multi-ticket cuts. Fixes, hotfixes and small follow-ups go CoS → Developer / Documenter / Reviewer directly. Reviewer PASS or WARN is still required before CoS pushes.

## Talk path

User talks only to CoS.
Handoffs are direct messages. CoS → PM → specialist for big multi-ticket cuts; fixes, hotfixes and small follow-ups go CoS → specialist, and reports come straight back to CoS.
On big cuts, reports go back the same way: specialist → PM → CoS.
The Project Donna channel is a log only. No bot acts on a channel post.

## CoS memory

Path: `.donna-team/memory.md` (workbench, not for GitHub unless the user says so). This is the only place decision memory lives.

- If a durable preference is missing: ask the user **one** question. Append date + answer. Do not ask it again.
- Do not store secrets, hostnames, personal paths, or extra emails in memory.

## Team skills

Path: `docs/internal/skills/` once it exists; otherwise `.donna-team/skills/`.

- Read a matching skill before inventing a process.
- After the same process works twice, CoS (or the specialist who ran it) writes a half-page skill.
- Do not paste skills into bot Descriptions.

## Working rules

1. Build the locked Description. Follow this file, [product-rules.md](product-rules.md) and the living catalogs ([definitions.md](definitions.md), [reuse.md](reuse.md)).
2. Prefer small diffs that compile; touch only what the cut needs.
3. Keep the Python API + TypeScript Next.js stack.
4. Keep Donna Apache-2.0; attribute MIT/Apache code you adapt.
5. Fail-closed and local-first stay the default.
6. Legal Assistant stays Single; Send is the approval; multi-step work uses Workflows.
7. When behaviour changes, add or adjust API tests in the same cut. Tests live in `/workspace/donna-tests` on the team computer, never in the repo, and are never committed. They must pass before every push. The run command is in `/workspace/donna-tests/README.txt`.
8. Docker Compose is the main install path and Linux native the second; those are the only two supported installs.
9. Route work across existing local model endpoints — do not train or fine-tune a legal model in this repo.

Hard stops for the product and the team are in [product-rules.md → Hard stops](product-rules.md#hard-stops).

## Clean / Prune

1. Update living docs in place; do not pile up superseding instruction files.
2. When replacing a feature or rule, remove the superseded docs/code (or snippets) from `main` in the same cut when safe.
3. Large features may add files; do not leave orphans that teach the old path.
4. Each changing rule lives in exactly one file; everything else links to it. History goes to `docs/archive/` with an archive header. Live rules are this file plus product-rules.md.

## Roles and audience

Roles (User, Admin, System Admin) and who sees what: [product-rules.md → Roles and who sees what](product-rules.md#roles-and-who-sees-what).

## Standards → Description

Before every cut is briefed, CoS locks a **Description** with the user. The team builds that Description — nothing else. If the build drifts, fix the build or re-lock Description with the user; do not silently reinterpret.

### Shape (required)

- **Audience:** `User:` or `Admin:` (one primary audience).
- **Description:** one short paragraph — what that audience can do after the cut, in plain English, matching the user’s ask. No system internals (no System Tools names, IDs, pins, spans, curl, journals).
- **Done-when:** 1–3 plain-English checks Reviewer can PASS/FAIL against.
- **Out of scope:** one line — what this cut does not do.

### Example

- Audience: `User:`
- Description: From Legal Assistant, the User can start a new chat on the current Matter; the current chat is saved to Assistant History and the composer clears for a fresh thread.
- Done-when: (1) New chat control is visible in LA; (2) prior thread appears in Assistant History; (3) Matter chip stays selected.
- Out of scope: History title/meta polish; Admin Debug.

## Standards → Definitions

For each cut, name the parts the Description introduces or reuses — plain English, tied to Audience.

- One line per part in the living glossary ([`docs/internal/definitions.md`](definitions.md)): **Term** — meaning for User or Admin (not how coded), plus any "Don't say" aliases.
- Prefer existing locked terms; new term only when nothing fits; add it to `definitions.md` in the same cut.
- If a definition would expose internals to Users, mark Admin- or System-internal — not User-facing.

## Standards → Naming

- Role names and User-facing label rules: [product-rules.md](product-rules.md#roles-and-who-sees-what).
- Code/docs identifiers: stable, consistent with Definitions; rename = update all call sites + `definitions.md` + `reuse.md` in the same cut.
- Do not invent a second name for an existing thing — locked names and "Don't say" aliases live in [`docs/internal/definitions.md`](definitions.md).

## Standards → Reuse

- Before adding a component/helper/pattern, check [`docs/internal/reuse.md`](reuse.md).
- If one exists, extend it; don’t clone.
- After a second successful use of a new pattern, add it to the registry (name, one-line purpose, where it lives).
- Bare-minimum cuts still reuse first; “small cut” is not a reason to duplicate.

**Living catalogs:** [`definitions.md`](definitions.md) (terms and names), [`reuse.md`](reuse.md), [`CHANGELOG.md`](CHANGELOG.md) (cut log with each locked Description).


**Packaging (CP-PACK):** System Tool disk packs live under `packages/tools/donna_tools/packs/` (`paths.tools`). Firm Skills live under `packages/skills/firm-skills/` (firm-*; repo-root `skills/` before 0.5.8) and load via `packages/skills` (`donna_skills`, `paths.skills`). Do not mix System Tools into the Skills path. Admin System Tools ≠ Skills ≠ LA Debug.

## Doc ownership

| Audience | Files | Who commits on workbench |
|---|---|---|
| User-facing | `README.md`, `docs/internal/product-ui.md` (User surfaces) | Documenter |
| Admin-facing (docs) | Admin sections in `docs/internal/product-ui.md`, changelog (`docs/internal/CHANGELOG.md`) | Documenter |
| Product rules and Reviewer checks | `docs/internal/product-rules.md` | Documenter, on the rule CoS locked with the user |
| System Admin (host/deploy) | `docs/install-*.md` | Documenter |
| Developer / architect | `docs/architecture.md`, `docs/api-surfaces.md`, `docs/configuration.md` | Developer, in the same ticket that changes the wiring |
| UX spec | `docs/internal/` | Researcher MODE B only when asked |
| Team process | this file, `.donna-team/` | CoS |
| Standards catalogs | `docs/internal/definitions.md`, `reuse.md` | Documenter |
| Docs index and archive | `docs/README.md`, `docs/archive/` | Documenter |

Documenter does not edit architecture/API/config docs.
Developer does not edit User-facing README / product-ui, or System Admin install docs, unless the ticket is a one-line fact fix and Documenter is not on the slice.

## Reviewer

Reviewer grades the workbench diff against [product-rules.md → Reviewer checks](product-rules.md#reviewer-checks) at the tip being reviewed. Output the rubric only. Do not implement.

Licences for building Donna: [product-rules.md → Licences](product-rules.md#licences).

## Ticket output shape

Specialists report to PM by direct message (to CoS on fixes, hotfixes and small follow-ups), short, then post a short log copy in the Project Donna channel:

- Developer: files touched; what a User can now do; how to run the slice on the workbench; open risks
- Documenter: files touched; what a User (or Admin / System Admin, if that audience) can now do; open doc gaps
- Reviewer: rubric only
- Researcher: five-candidate cap unless PM asks for more
- PM → CoS: Now / Blocked / Next / Need from user (yes/no)

## Stops

Specialists: two failed attempts, then notify PM (or CoS if no PM on the slice).
PM: if a specialist goes silent, re-ping them once by direct message, then tell CoS.
CoS: three failed attempts, then ask the user.
Never paste keys or tokens into chat.
