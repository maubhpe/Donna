# packages/connectors

Admin-gated connector policy for Graph, MCP, generic HTTP, web_search, and fetch_url.

Default **Off** / fail-closed. Admin enables via System Tools: skill On **and** a named
endpoint on the matching connector (enabling without an endpoint is refused). No silent
cloud fallback. Bash is out of scope (forever forbidden in the harness).

This package ships policy helpers (`donna_connectors.policy`). Invoke lives in the API sandbox;
`donna_api.connectors_gate` syncs connector enable with System Tool skill toggles.
