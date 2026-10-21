# Sideload the Donna Word add-in

The add-in is an Office.js task pane that talks **only** to the local Donna
API. The API origin comes from config (`app.bind` + `app.api_port`, default
loopback `127.0.0.1:8080`). There are no Microsoft Graph calls, no Microsoft
365 cloud APIs, and no CDN `office.js`.

## Prerequisites

1. Donna API is running and listening on the configured bind (native default
   `127.0.0.1`). Confirm `http://127.0.0.1:8080/health` (or the bind/port
   from your `donna.yaml`).
2. Word for Windows (desktop).
3. A Donna account (email + password). The pane uses `POST /v1/auth/token`.

## Files

| Path | Role |
| --- | --- |
| `apps/web/office/manifest.xml` | Static manifest matching the example config loopback |
| `GET /office/manifest.xml` | Manifest generated from live `app.bind` / `app.api_port` |
| `GET /office/taskpane.html` | Task pane (served by the API) |
| `GET /office/config.json` | `{ api_origin }` from config; Graph flags false |

If you changed `app.bind` or `app.api_port`, download the generated
manifest from the running API rather than the static file.

## Sideload (trusted catalog)

1. Copy `manifest.xml` into a folder, for example `apps/web/office/catalog`.
   `apps/web/office/sideload.ps1` does that copy.
2. Word → **File** → **Options** → **Trust Center** → **Trust Center
   Settings** → **Trusted Add-in Catalogs**.
3. Add the catalog folder. Check **Show in Menu**. OK.
4. Restart Word.
5. **Insert** → **My Add-ins** → **Shared Folder** → **Donna**.

## Sideload (Upload My Add-in)

In Microsoft 365 Word: **Insert** → **Add-ins** → **Upload My Add-in** →
select `manifest.xml`. SourceLocation must be reachable (the local API).

## Use

Sign in with the local Donna email and password (`POST /v1/auth/token`).
Pick a matter, then:

- **Insert output** -- `POST /v1/office/insert` `mode=output`, then Office.js
- **Insert citations** -- `POST /v1/office/insert` `mode=citations`, then
  `POST /v1/office/cite` and `GET /v1/files/{id}/span` for each pin
- **Insert last answer** -- `POST /v1/office/insert` `mode=answer` plus span pins

Pins carry `file_id`, ordinal, and `start`/`end` from vault chunks. The pane
never calls Graph, MCP, generic HTTP, or web_search. `api_origin` must be
loopback or same-origin; `graph.microsoft.com` is refused.
