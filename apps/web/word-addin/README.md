# Donna Word add-in (scaffold)

Sideload locally. **Not required for web v1.**

This folder is an original Donna scaffold. It is not a copy of any AGPL add-in.

The task pane talks **only** to the Donna API:

- same-origin, or
- `app.public_url` from `config/donna.yaml`

There is no Microsoft Graph client. There is no fetch to arbitrary URLs. Graph, MCP, and generic HTTP connectors stay off.

## Sideload

1. Install and run Donna (web v1). Set `app.public_url` if the add-in will be hosted off loopback.
2. Render the manifest placeholders from config (no network):

   ```bash
   python3 apps/web/word-addin/render_manifest.py --config config/donna.yaml
   ```

   That writes `manifest.rendered.xml` next to `manifest.xml`. The committed `manifest.xml` keeps `{{app.public_url}}` placeholders on purpose (no hardcoded hosts).
3. In Word: Insert → Add-ins → Upload My Add-in (or **Sideload**) and choose `manifest.rendered.xml`.
4. Serve this folder from the same origin as `app.public_url` (or the web process). The pane pings Donna `/health` only.

Office.js is not loaded from a public CDN here. If the Word host injects `Office`, the pane uses `Office.onReady`; otherwise it binds on `DOMContentLoaded`.

Web v1 does not depend on this add-in.
