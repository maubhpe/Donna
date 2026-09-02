# Donna

Donna is a **local-only** legal work application. It helps teams work matters with a vault, cited assistants, specialist workers, and optional Word insert/cite — all on localhost, a private network, and/or Docker. Optional online providers stay **off** until an admin enables them. There is no silent cloud fallback.

## What you get

| Area | Role |
|------|------|
| **API** (`apps/api`) | Auth, matters, vault, assistants, admin, `/v1` HTTP API |
| **Worker** (`apps/worker`) | Background jobs (ARQ) for long-running specialist work |
| **Web (Python)** (`apps/web`) | Lightweight Uvicorn web process (installers may start it) |
| **Web (Next.js)** (`apps/web-next`) | Primary UI against `/v1` — local Next on `127.0.0.1:3001` |
| **Office** (`apps/office`, `apps/word-addin`) | Local Office.js task pane (no M365 cloud / CDN `office.js`) |
| **Packages** | Shared Python libs, harness, skills, connectors |
| **Skills** (`skills/`) | On-disk skill definitions for the closed-tool sandbox |
| **Deploy** (`deploy/`) | Compose, Dockerfiles, Ubuntu/Docker installers, Helm/PCAI recipes |
| **Config templates** (`config/`) | Examples only — live secrets never live in this repo |

Defaults: fail-closed egress allowlist, empty inference URL (no public OpenAI default), MinIO as local S3-compatible object store (not AWS), Qdrant for vectors, API listen on loopback (`127.0.0.1`).

## Repository vs runtime

This repository is **source only**. Live instance config belongs in a sibling runtime directory:

```text
GrokBot/
  Donna/          # this repo (clone / build)
  donna-run/      # runtime: config, data, logs (create locally; do not commit)
```

Override the runtime root with `DONNA_RUN` if needed. Templates: `config/donna.yaml.example`. Details: `config/README.md` and [docs/configuration.md](docs/configuration.md).

**You must supply locally (never commit):**

- `donna-run/config/donna.yaml` — copied from the example on first install
- Secrets seeded into that file / companion `compose.env` (installers can generate empty secrets)
- Optional inference endpoint (`inference.base_url`) if you run a local model host (for example Ollama on the same machine)
- Postgres / Redis / MinIO / Qdrant — provided by Compose, or pointed at your own private services for a native install

## Install with Docker (default)

Prerequisites: Docker Engine + Compose plugin. From the repo root:

```bash
./deploy/install-docker.sh
```

Or the Ubuntu/Debian wrapper (Compose by default):

```bash
./deploy/install.sh          # non-root → ../donna-run/config/
sudo ./deploy/install.sh     # root → /etc/donna/
```

Installers copy the example config **only if missing**, render Compose env, build from source, and wait for API `/health`. They do not overwrite existing config, destroy volumes, or auto-pull model weights. First build may pull public base images and PyPI unless you mirrored them.

Manual Compose path: see [docs/install-docker.md](docs/install-docker.md).

## Install without Docker (native)

Install Postgres, Redis, MinIO (or other S3-compatible store), and Qdrant yourself. Point `postgres.*`, `redis.*`, `s3.*`, and `vector.*` in `donna.yaml`. Then run API / web / worker with `PYTHONPATH` as in [docs/install-ubuntu.md](docs/install-ubuntu.md). Native listen uses `app.bind` (default `127.0.0.1`); do not set `DONNA_CONTAINER_BIND` on native runs.

## Quick API health check (dev)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r apps/api/requirements.txt
export PYTHONPATH="packages/shared-py:packages/harness:packages/skills:packages/connectors:apps/api"
export DONNA_CONFIG="${DONNA_CONFIG:-$PWD/../donna-run/config/donna.yaml}"
python -m donna_api
```


## Next.js UI (port 3001)

The App Router UI lives in `apps/web-next` and binds to loopback port **3001**.

```bash
cd apps/web-next
npm install
npm run dev      # http://127.0.0.1:3001
# npm run build && npm start
```


Point the UI at your local API `/v1` (Compose or native). Word sideload: [docs/word-addin.md](docs/word-addin.md).

## Documentation

| Doc | Topic |
|-----|--------|
| [docs/install-docker.md](docs/install-docker.md) | Docker Compose install |
| [docs/install-ubuntu.md](docs/install-ubuntu.md) | Native Ubuntu/Debian |
| [docs/install-pcai.md](docs/install-pcai.md) | HPE PCAI import |
| [docs/configuration.md](docs/configuration.md) | Config and runtime layout |
| [docs/architecture.md](docs/architecture.md) | Component overview |
| [docs/word-addin.md](docs/word-addin.md) | Local Word task pane |

Index: [docs/README.md](docs/README.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
