# Donna team process

Not product law. Product law lives in the Project Donna channel Description.
CoS reads this before delegating. Specialists obey it; they do not rewrite it.

## Planes

- **Workbench:** GrokBot team computer. Clone of `maubhpe/Donna`, internet, Docker.
- **GitHub:** `maubhpe/Donna`. CoS is the only writer.
- **Beast / any personal machine:** not a team plane. Do not name, request, or assume extra hosts. If a required machine is not attached, stop and ask the user.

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
- Beast (and any runtime checkout) is pull-only. No commits there.
- User local work: branch `mauro/<short-name>` off current `main`, commit locally, do not push. Hand the branch to the workbench as a bundle/patch or by asking CoS to take the files. Then Reviewer → CoS push `main`.
- After push: user and runtime checkouts `git pull` on `main`.

## Talk path

User talks only to CoS.
PM and specialists work in the Project Donna channel only.
If a specialist is in a DM: move the work to that channel before writing.

## CoS memory

Path: `.donna-team/memory.md` (workbench, not for GitHub unless the user says so).

- If a durable preference is missing: ask the user **one** question. Append date + answer. Do not ask it again.
- Do not store secrets, hostnames, personal paths, or extra emails in memory.

## Team skills

Path: `docs/internal/skills/` once it exists; otherwise `.donna-team/skills/`.

- Read a matching skill before inventing a process.
- After the same process works twice, CoS (or the specialist who ran it) writes a half-page skill.
- Do not paste skills into bot Descriptions.

## Doc ownership

| Audience | Files | Who commits on workbench |
|---|---|---|
| Lawyer / operator | `README.md`, `docs/install-*.md`, `docs/internal/product-ui.md`, changelog | Documenter |
| Developer / architect | `docs/architecture.md`, `docs/api-surfaces.md`, `docs/configuration.md` | Developer, in the same ticket that changes the wiring |
| UX spec | `docs/specs/` | Researcher MODE B only when asked |
| Team process | this file, `.donna-team/` | CoS |

Documenter does not edit architecture/API/config docs.
Developer does not edit lawyer README/install/product-ui unless the ticket is a one-line fact fix and Documenter is not on the slice.

## Licenses (building Donna)

- **Block:** AGPL (do not vendor, do not paste, do not run as Donna server code).
- **Warn CoS → user yes/no:** GPL v2/v3, LGPL, MPL-2.0 / EPL / CDDL, SSPL / Elastic / BSL / Commons Clause / Polyform, CC-BY-NC / NC weights, missing or unknown SPDX.
- **No halt:** MIT, BSD, Apache-2.0 (keep NOTICE / copyright).
- Mike OSS / AGPL legal-app trees: feel and capability reference only. Never a source tree.

## Reviewer gates

FAIL:

- Administration items in primary lawyer nav
- Command Center is filters/tables instead of graphs-first
- Visible composer chips other than: **Prompts, Playbook, Workflow, Fill, Preview**

WARN: license warn-class used without a user yes on record.

Review on the workbench diff. Output the rubric only. Do not implement.

## Ticket output shape

Specialists post in-channel, short:

- Developer: files touched; what a lawyer can now do; how to run the slice on the workbench; open risks
- Documenter: files touched; what a lawyer/operator can now do; open doc gaps
- Reviewer: rubric only
- Researcher: five-candidate cap unless PM asks for more
- PM → CoS: Now / Blocked / Next / Need from user (yes/no)

## Stops

Specialists: two failed attempts, then notify PM (or CoS if no PM on the slice).
CoS: three failed attempts, then ask the user.
Never paste keys or tokens into chat.
