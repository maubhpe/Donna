# Configuration

Donna has one config file per **instance**. Application code loads `DONNA_CONFIG` (or the Compose mount of that file). Compose environment variables map 1:1 to the same keys (uppercase, double underscore for nesting: `app.bind` → `APP__BIND`).

**Templates** live in the repo at `config/donna.yaml.example`.
**Live** files default to the sibling runtime directory `../donna-run/config/donna.yaml` and `../donna-run/config/compose.env` (override with `DONNA_RUN` or `--config`). Installers never overwrite an existing file. Empty secret fields are generated on install.

## Key groups

| Group | Purpose |
| --- | --- |
| `app` | Name, bind address, web/api hosts and ports, public URL, log flags, Docker `image_tag` (empty = Donna version; `APP__IMAGE_TAG`) |
| `paths` | Data, config, logs, skills (firm), tools (System Tool packs), tmp, volume names. `paths.skills` (env `PATHS__SKILLS`) defaults to `./packages/skills/firm-skills` since 0.5.8; the old default `./skills` (also `skills`, `/app/skills`, or the repo-root `skills` folder written in full) is read as the new folder, so existing installs need no edit; a custom path is used as given. |
| `postgres` | Host, ports, database, role, password, sslmode |
| `redis` | Host, ports, db, password, optional `dsn` (in-cluster ARQ queue; never a public Redis) |
| `s3` | MinIO/S3 endpoint parts, keys, path-style, TLS. **Two lanes on one endpoint today:** Matter vault + Outputs use `bucket` / prefix (`{matter_id}/…` and `{matter_id}/outputs/…`); Library shelf/templates use `library_bucket` / `library_prefix` (empty `library_bucket` → same bucket + Library prefix only). Filled/new Office files never write to the Library lane. |
| `vector` | Qdrant only. host/endpoint/collection. Empty URL skips vector (FTS-only). |
| `inference` | OpenAI-compatible `base_url` (empty by default), models, telemetry off, optional `routes` (cw-3 task-class) |
| `auth` | Session/CSRF secrets, cookie flags, OIDC hook fields |
| `egress` | `network_mode: private`, `allow_public_endpoints: false`, fail-closed `allowlist` |
| `skills` | Optional. `licence_approvals`: exact approval entries `"<skill id>|<licence>|<license_modified>"` for Skills whose licence needs the user's yes (GPL, changed LGPL, MPL, EPL, SSPL-class incl. BUSL, BSD-4-Clause, proprietary, unknown/missing). `<licence>` is the normalised SPDX expression (`NOASSERTION` if missing); `<license_modified>` is `true`, `false` or `unset`. Example `["my-skill|GPL-3.0-only|unset"]`. If the Skill id, licence or license_modified changes, approve again. Bare Skill ids (old format) approve nothing. Default `[]`. Combined with the Admin settings row `skills.licence_approvals`. AGPL is never allowed. |
| `sidecar` | Optional. `allowlist` of local binaries for `run_sidecar` (default `[docling]`; **empty list = deny all**). `timeout_sec` optional. No shell string; network off. |

## Private defaults

- `inference.base_url` starts empty. There is no public OpenAI URL in the example or in code.
- `inference.routes` (optional) maps task classes (`chat`, `plan`, `embed`, `draft`, …) to a model id or `{model, base_url, api_key}`. `review` is used by Review Tables Library columns (unless a reviewer Worker Agent has its own model). All destinations still pass fail-closed egress after loopback rewrite.
- Installers do not auto-pull Ollama weights.
- `egress.allow_public_endpoints` is false and `egress.network_mode` is `private`.
- Private mode is an **allowlist that fails closed**. A destination that is not on `egress.allowlist` is denied. This is not a public-host denylist.
- A public hostname on **general** egress (S3, vector, Redis) requires `allow_public_endpoints: true` **and** an allowlist entry. **Exception:** Admin-configured inference / Model Provider `base_url` (gateway + discover/test) may be a public IP:port or http(s) host without flipping that flag; empty `base_url` still refuses any call (no OpenAI default).
- Compose publishes host ports on `app.bind` (default loopback).
- Object storage default is local MinIO (`s3.driver: minio`). That is S3-compatible storage, not AWS.
- Native API/web listen on `app.bind` (default `127.0.0.1`), overlay `APP__BIND` or `DONNA_CONTAINER_BIND`. Native never defaults to `0.0.0.0`.
- Native web (`apps/web`, `npm run start` → `scripts/start-native.sh`) takes its host from the same `listen_host` as the API and its port from `APP__WEB_PORT`, then `PORT`, then `app.web_port`; it finds `donna.yaml` the API's way (`DONNA_CONFIG`, else `config/donna.yaml` under the repo root). No usable config → `127.0.0.1:3000`, as the API falls back. Needs Python 3 with PyYAML. Docker's `web` image does not use it.
- Compose sets `DONNA_CONTAINER_BIND=0.0.0.0` inside the container only. Host publish stays `app.bind` / `APP__BIND`.

## First boot vs Admin UI

P0 seeds from the file. After P1, the Admin UI is the live source of truth for providers, object store, vector store, users, and egress, persisted in Postgres. The file remains the bootstrap and the contract for Docker Compose (primary install) and Linux native (secondary install).

## Environment overlay

Any scalar or list in the YAML can be overridden by an environment variable of the same path. Lists are comma-separated. Booleans accept `true`/`false`.

Do not put machine usernames, host IPs of operator workstations, or real secrets in the example file. Generated secrets stay in the instance `donna.yaml` under `donna-run/` (outside the git tree). Leftover `config/donna.yaml` / `config/compose.env` paths remain gitignored for safety.

## Word add-in origin

The Office task pane reads `/office/config.json`, which returns `api_origin`
from `app.bind` and `app.api_port` (the same helpers as `donna_shared.config.api_url`).
Do not point the add-in at Graph or any Microsoft 365 cloud host.

## Retired key groups

Unknown top-level groups are ignored when the config loads. An older `donna.yaml` that still has a `pcai:` block keeps loading; nothing reads it any more, and it can be deleted. Its old `pcai.image_tag` no longer sets the image tag; use `app.image_tag` instead.
