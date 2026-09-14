# packages/connectors

Admin-gated connector policy for Graph, MCP, generic HTTP, web_search, and fetch_url.

Default **Off** / fail-closed. Admin enables via System Tools (and connector endpoint
config). No silent cloud fallback. Bash is out of scope (forever forbidden in the harness).

This package ships policy helpers (`donna_connectors.policy`). Invoke lives in the API sandbox.
