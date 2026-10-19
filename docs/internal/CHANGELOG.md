# Donna changelog

Audience: System Admin and Admin.

Donna's version number lives in [`VERSION`](VERSION). Each time a cut lands on `main`, the minor version goes up by one, and a new entry goes at the top of this file. One cut can include several commits or PRs. How to bump is in [TEAM.md → Versioning](TEAM.md#versioning).

## 0.5.0 (2026-10-19)

- **Deleting a Matter works.** Choose **Delete** from a Matter's menu on the Matters list and confirm. The Matter is removed along with its files, history and Memory. Before this, it showed "Internal Server Error" and nothing was deleted.
- **Deleting a Library works.** Click **Delete library** and confirm. The Library and everything in it are removed. Any Matter that was using it simply stops using it, and that Matter's own files aren't touched.
- **One confirmation for both.** Library delete now asks with the same in-app tile as Matter delete, "Delete <name>? This cannot be undone", with **Delete** and **Cancel** buttons, instead of the browser's pop-up.

## 0.4.0 (2026-10-19)

First numbered release. Everything on `main` up to and including this cut ships as 0.4.0.

- **One version number.** Donna's version is kept in one file, `docs/internal/VERSION`. Every place that shows a version now reads 0.4.0: the Docker image tags, the Helm chart, the example config, the web app, the api and web services, and the Office and Word add-ins.
- **Fresh installs are tagged 0.4.0.** A new Docker install with no overrides tags the web, api and worker images as 0.4.0.
- **Installs stop on a mismatch.** The install and update scripts check that every version spot agrees before they build anything, and stop if one doesn't.
- **Existing installs keep their tag.** An existing `donna.yaml` keeps its own image tag (for example 0.3.0). The installer prints a note when that tag differs from the current version, and nothing is changed for you.
- **Architecture doc.** It now describes the containers Donna actually runs, the model server on the host, and the trust zones, and it points to the version file instead of naming a number.
