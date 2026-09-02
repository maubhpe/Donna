# Donna Word add-in

Office.js task pane. Talks **only** to the local Donna API origin from config
(default bind `127.0.0.1`). No Microsoft Graph, no Microsoft 365 cloud, no CDN
`office.js`.

Sideload: see `docs/word-addin.md`. Serve the pane from the running API at
`/office/taskpane.html`. Manifest: `GET /office/manifest.xml` (generated from
`app.bind` + `app.api_port`) or the static `manifest.xml` that matches the
example config loopback.

Insert/cite: `POST /v1/office/insert`, `POST /v1/office/cite`, `GET /v1/files/{id}/span`. Relative `/v1` on the local origin. No Graph.
