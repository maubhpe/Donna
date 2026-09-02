# Donna web (Next.js)

v0.1 App Router TypeScript shell. Product name in the UI is Donna.

Python apps/web/donna_web is still the live production UI until cutover. This directory is source only.
Do not start a dev server unless that gate is lifted.
Node package install is still gated.

## Later (gated)

From this directory, after install is allowed: install Node packages, then run the package.json dev script.

The dev script binds 127.0.0.1:3001. Python web stays on its own port.
Browser calls same-origin /v1/ . next.config.mjs rewrites that prefix to the loopback API at 127.0.0.1 port 8080, or DONNA_API_ORIGIN when it is loopback. Public hosts are refused.

Do not set a public DONNA_API_ORIGIN. Native bind stays 127.0.0.1.

## Auth

Cookie plus CSRF, same as apps/web/donna_web/ui.html talking to FastAPI:

- POST /v1/auth/login body email and password
- GET /v1/auth/me
- POST /v1/auth/logout

Session cookie donna_session (HttpOnly). CSRF cookie donna_session_csrf is sent as X-CSRF-Token on non-GET requests. credentials include.

Login is /login. After a successful login the shell goes to /. Nav is Home and Matters only.

## Not in v0.1

No Tailwind. No CDN fonts or analytics. No Graph, Better Auth, Google/X, or public OAuth. No slogans. Python donna_web is not overwritten.

## Matters and Recent Matters (phase 3)

- **Matters** pane lists `/v1/matters` with title and client; open on click; create via the in-pane form (same fields as New Matter). Client-side search filters the list. Empty states explain next steps.
- **Recent Matters** shows up to 20 IDs from `donna.recentMatterIds` localStorage (via `lib/recents.ts`), matched against the loaded matters list.
- Rail **Search** (magnifying glass) submits to `/?pane=matters&q=…` — Matters-scoped title/metadata filter only; still loopback `/v1`.
- Delete/archive is not exposed in the UI in this cut (API hard-delete exists; soft-delete can wait).
