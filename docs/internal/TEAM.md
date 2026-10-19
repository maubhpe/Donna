# Donna team process

Not product law. Product law lives in the Project Donna channel Description.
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

- Donna has one version number, in `docs/internal/VERSION`. Nothing else is edited by hand.
- Each time a cut lands on `main`, CoS raises the minor version by one (0.4.0 → 0.5.0). One cut can contain several commits or PRs; it is still one bump.
- To bump: edit `docs/internal/VERSION`, run `python3 deploy/version_sync.py --write`, then `python3 deploy/version_sync.py` to confirm every spot agrees.
- Documenter adds the new entry at the top of `docs/internal/CHANGELOG.md` in the same cut: version, date, and what a System Admin or Admin can now do.
- Past releases are not tagged in git.

## Talk path

User talks only to CoS.
Handoffs are direct messages, in this order: CoS → PM → specialist.
Reports go back the same way: specialist → PM → CoS.
The Project Donna channel is a log only. No bot acts on a channel post.

## CoS memory

Path: `.donna-team/memory.md` (workbench, not for GitHub unless the user says so).

- If a durable preference is missing: ask the user **one** question. Append date + answer. Do not ask it again.
- Do not store secrets, hostnames, personal paths, or extra emails in memory.

## Team skills

Path: `docs/internal/skills/` once it exists; otherwise `.donna-team/skills/`.

- Read a matching skill before inventing a process.
- After the same process works twice, CoS (or the specialist who ran it) writes a half-page skill.
- Do not paste skills into bot Descriptions.

## Standards → Audience

In-app roles are **two only**. Do not invent others.

| Role | Meaning |
|---|---|
| **User** | Day-to-day Donna account. Product copy may say lawyer(s) or “Users are lawyers”; the TEAM.md role name is **User**. |
| **Admin** | A User who also has Administration panel access. The **only** delta vs User is Administration. |

**Scrap:** Operator as a role or label; Partner / Associate ladders as roles.

**System Admin** (sysadmin) means the host/deploy person (install, update, Docker, PCAI) when we must name that person. It is **not** the in-app Admin role and must never be conflated with it.

### Surfaces by audience

- **User-facing** (lawyer surfaces): Assistant, Matters, Libraries, Workflows, Review Tables, Settings. Human language only. No System Tools names, vault/bucket IDs, pins, spans, curl, run journals, or Admin Debug.
- **Admin-facing:** Administration (Providers, Models, Skills, System Tools, Object Storage, Debug). Plumbing OK here; never dump into User chat or User-facing replies.
- **System-internal:** packages, tool runtime, journals, cites/pins/spans, egress — product code and Admin Debug only.
- **Hard rule:** if a User would not need it for legal work, it is not User-facing.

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

- One line per part in the living glossary ([`docs/internal/definitions.md`](definitions.md)): **Term** — meaning for User or Admin (not how coded).
- Prefer existing locked terms; new term only when nothing fits; add it to `definitions.md` in the same cut.
- If a definition would expose internals to Users, mark Admin- or System-internal — not User-facing.

## Standards → Naming

- Product roles: **User**, **Admin** only. Host/deploy person: **System Admin** (not an in-app role).
- Product copy may say lawyer(s); TEAM/code role stays User.
- User-facing labels: human words. No System Tool ids, vault/bucket ids, pins, spans in User UI or replies.
- Code/docs identifiers: stable, consistent with Definitions; rename = update all call sites + `definitions.md` + `naming.md` + `reuse.md` in the same cut.
- Do not invent a second name for an existing thing — locked names live in [`docs/internal/naming.md`](naming.md).

## Standards → Reuse

- Before adding a component/helper/pattern, check [`docs/internal/reuse.md`](reuse.md).
- If one exists, extend it; don’t clone.
- After a second successful use of a new pattern, add it to the registry (name, one-line purpose, where it lives).
- Bare-minimum cuts still reuse first; “small cut” is not a reason to duplicate.

**Living catalogs** (not Audience — Audience stays in TEAM only): [`definitions.md`](definitions.md), [`naming.md`](naming.md), [`reuse.md`](reuse.md), [`descriptions.md`](descriptions.md).


**Packaging (CP-PACK):** System Tool disk packs live under `packages/tools/donna_tools/packs/` (`paths.tools`). Firm Skills stay under repo-root `skills/` (firm-*) and load via `packages/skills` (`donna_skills`, `paths.skills`). Do not mix System Tools into the Skills path. Admin System Tools ≠ Skills ≠ LA Debug. User-facing docs never teach System Tool ids.
**Live Op Rules + Clean/Prune + Hard stops:** [`docs/internal/upgrade-instructions.md`](upgrade-instructions.md) (Operating rules (live) section). Do not invent a second process file for them.

## Doc ownership

| Audience | Files | Who commits on workbench |
|---|---|---|
| User-facing | `README.md`, `docs/internal/product-ui.md` (User surfaces), changelog (`docs/internal/CHANGELOG.md`) | Documenter |
| Admin-facing (docs) | Admin sections in `docs/internal/product-ui.md`, `docs/internal/update-status.md` | Documenter |
| System Admin (host/deploy) | `docs/install-*.md` | Documenter |
| Developer / architect | `docs/architecture.md`, `docs/api-surfaces.md`, `docs/configuration.md` | Developer, in the same ticket that changes the wiring |
| UX spec | `docs/specs/` | Researcher MODE B only when asked |
| Team process | this file, `.donna-team/` | CoS |
| Standards catalogs | `docs/internal/definitions.md`, `naming.md`, `reuse.md`, `descriptions.md` | Documenter (with CoS on Description log) |

Documenter does not edit architecture/API/config docs.
Developer does not edit User-facing README / product-ui, or System Admin install docs, unless the ticket is a one-line fact fix and Documenter is not on the slice.

## Licenses (building Donna)

- **Block:** AGPL (do not vendor, do not paste, do not run as Donna server code).
- **Warn CoS → user yes/no:** GPL v2/v3, LGPL, MPL-2.0 / EPL / CDDL, SSPL / Elastic / BSL / Commons Clause / Polyform, CC-BY-NC / NC weights, missing or unknown SPDX.
- **No halt:** MIT, BSD, Apache-2.0 (keep NOTICE / copyright).
- Mike OSS / AGPL legal-app trees: feel and capability reference only. Never a source tree.

## Reviewer gates

FAIL:

- Administration items in primary lawyer nav
- Command Center is filters/tables instead of graphs-first
- Visible composer chips other than: **Prompts, Playbook, Use Library, Fill PDF Form**

WARN: license warn-class used without a user yes on record.

Review on the workbench diff. Output the rubric only. Do not implement.

## Ticket output shape

Specialists report to PM by direct message, short, then post a short log copy in the Project Donna channel:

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
