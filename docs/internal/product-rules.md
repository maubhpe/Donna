# Donna product rules

Audience: the Donna team (CoS, PM, Developer, Documenter, Reviewer, Researcher) and Admins.

This page is the single home for Donna's product rules and the Reviewer's FAIL/WARN checks. Other docs link here; they do not restate these rules. Team process (who does what, versioning, talk path) is in [TEAM.md](TEAM.md). Words and names are in [definitions.md](definitions.md). How each screen behaves today is in [product-ui.md](product-ui.md).

To change a rule, edit it here in the same cut that changes the product.

## Goal

Donna is a local-only legal app for a law firm, in the class of Harvey.

- Mike OSS is a reference for feel and capability only. It is never a source tree (it is AGPL).
- Eigent is the reference for how Donna works as an agent: plan, delegate, act. It is not a product to embed.
- Simpler beats ceremony. The User states an outcome and Donna runs; **Send** is the approval.
- Simple does not mean thin: dense layouts, modern controls and a continuous canvas.

## Roles and who sees what

Donna has two in-app roles. Do not invent others.

| Role | Meaning |
|---|---|
| **User** | The day-to-day Donna account. Product copy may say lawyer(s); the role name is User. |
| **Admin** | A User who can also open the Administration panel. Administration is the only difference from a User. |

**System Admin** is the person who installs, updates and hosts Donna (Docker, or Linux native). It is not an in-app role and is never the same thing as Admin.

Never use as a role or label: Operator; Partner / Associate ladders.

### Who sees what

- **User-facing** (Legal Assistant, Matters, Libraries, Workflows, Review Tables, Settings, and the User README): human language only. No System Tool names or ids, storage lane jargon (vault, bucket keys), quote-locator plumbing (pin, span), RAG or chunk internals, cURL, run journals, or Admin Debug detail.
- **Admin-facing** (Administration: Model Providers, Models, Object Storage, Vector DB, Users/Groups, Command Center, System Tools, Skills, Debug): plumbing is fine here, but never dumped into User chat or User-facing replies.
- **System-internal** (packages, tool runtime, journals, cite anchors, egress): code and Admin Debug only.
- If a User would not need it for legal work, it is not User-facing.

## Surfaces

- **Legal Assistant:** grounded chat over the open matter. Send runs. Citations beat vibe.
- **Matters:** one client matter each — Matter Files, history, Memory, and work running on that matter.
- **Matter Files / Matter Outputs:** case documents on a matter, and the write lane for produced or filled files. Library files are never overwritten.
- **Libraries:** the firm shelf (legislation, forms, precedents, playbooks). Not a second matter file store. Turning a Library on for a matter is not a second approval. Publishing into the firm shelf is explicit.
- **Memory:** standing notes (user / matter / firm) that feed into the next run. Local only.
- **Document review:** read, mark up and redline on the matter.
- **Review Tables:** the same questions across a set of documents; every cell cites a quote and its place. There is no separate Tabular Review rail.
- **Workflows:** reusable matter jobs the User starts.
- **Research:** authorities the User can check. No unsourced legal conclusions.
- **Command Center:** an Admin page under Administration that shows how the firm is using Donna. For now it shows usage. It is not the User home.
- **Fill PDF Form:** a composer action that fills a PDF form and writes the result to Matter Outputs only.

## Composer chips

Visible composer chips, in this order (five chips since 0.5.4, WORKFLOWS UPLIFT, 2026-10-19):

1. **Prompts**
2. **Playbook**
3. **Workflow**
4. **Use Library**
5. **Fill PDF Form**

This is the only place in the repo that lists the chips. Other docs link here. The Matter picker and New chat belong to the bar at the top of the Legal Assistant pane, not to the composer. The chips are the composer's own row. Controls such as the model picker, Debug On/Off and (+) upload are composer chrome, not chips.

## Screens

- **User home:** a greeting or the matter name, one composer, a few quick starts. No second toolbar.
- **User nav:** Legal Assistant, Matters, Libraries, Workflows, Review Tables. Recents collapsed.
- **Administration** is a separate door, not in the primary User nav. Command Center lives behind it.
- Chat Agent name and instructions live under **User → Settings**, not an Agents admin door.
- No pun empty states. A live result beats decoration.

## Agentic stance

- The User states an outcome; Donna plans, uses local tools, and writes work product on that matter.
- Send is the approval. There is no plan-interrupt gate in the composer.
- Prefer one vertical slice a User can finish over new chrome.

## Product baseline (always on)

- Local-only by default and fail closed. No silent cloud fallback.
- Matter Outputs are the write lane. Library files are never overwritten.
- Previews and Office/PDF fills are saved only as Matter Outputs.
- Closed tools are always available inside the local sandbox. The tool list and tiers live in [architecture.md → Constitution tools](../architecture.md#constitution-tools-a--b).
- Docling is the default document reader.
- Quoting and citing must verify the quote's place in the source. No invented places.

## Admin-gated tools

Off by default until an Admin names an endpoint and turns the tool on:

- MCP, URL fetch, web search, Microsoft Graph, and public model servers the Admin typed in.
- Cloud document systems and uploading matter files to a network stay off until the User names the target.

## README rule

The root README stays human. No endpoint dumps in the main README. The User README does not teach System-internal storage, cite plumbing or how tools are called.

## Hard stops

Donna (the product) and the team building it never do these without the user naming it first:

1. Paste, vendor or run AGPL code as Donna code.
2. Fall back silently to a cloud or public model (no public OpenAI default).
3. Email, file, deploy, push, or talk to a network the user did not name.
4. Show System plumbing on User-facing surfaces (see [Who sees what](#who-sees-what) and [definitions.md](definitions.md)).

## Licences

Donna itself stays Apache-2.0. Code and imported Skills follow one rule:

- **Pass, no stop:** MIT, Apache-2.0, BSD (2-Clause, 3-Clause, 3-Clause-Clear, 0BSD), Boost (BSL-1.0), and unchanged LGPL used as a separate dependency. Keep NOTICE and copyright.
- **Always blocked:** AGPL, any variant. No approval lifts it.
- **Blocked until approved:** GPL; LGPL that was modified or copied in; MPL; EPL; BSD-4-Clause; SSPL-class (SSPL, BUSL / Business Source, Elastic, Commons Clause, including "Apache-2.0 WITH Commons Clause"); proprietary; unknown or missing SPDX. For code this is the user's yes on record; for an imported Skill it is an Admin approving that Skill.

### Skill licence check

- A Skill (or its pack manifest) declares its licence in `license`. LGPL counts as unchanged only when the Skill also declares `license_modified: false`; if the field is missing, Donna treats the LGPL as changed.
- An Admin approves one Skill by adding an entry `<skill id>|<licence>|<license_modified>` to the `skills.licence_approvals` setting (Administration settings or `donna.yaml`). `<licence>` is the SPDX expression (`NOASSERTION` when missing); `<license_modified>` is `true`, `false` or `unset`. If the Skill id, licence or `license_modified` changes, the entry no longer matches and the Skill needs approval again. Old entries that list only a Skill id approve nothing.
- Admins see the licence name and the exact entry to add. Users see plain words only: "This Skill can't be added yet. Its terms of use need an Administrator's approval first." (or, for AGPL, "This Skill can't be added. Its terms of use aren't allowed in Donna.").

## Reviewer checks

Reviewer grades the workbench diff against these checks at the tip being reviewed, and outputs the rubric only.

FAIL if:

- Administration items appear in the primary User nav.
- Any visible composer chip is not in [Composer chips](#composer-chips).
- A User-facing surface or the User README shows System-internal jargon (see [Who sees what](#who-sees-what)). Admin Debug and Admin-only docs may keep plumbing.
- Something writes over Library files instead of Matter Outputs.

WARN if:

- A licence that needs a yes (see [Licences](#licences)) is introduced without the user's yes on record.
- Operator appears as a product role or label.
