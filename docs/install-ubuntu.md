# Install on Ubuntu/Debian

Default path uses Docker Compose, build from source. A native (non-Docker)
path is outlined below.

## Prerequisites

- Ubuntu or Debian
- `python3` and `python3-yaml` already installed from your local apt source
- For the default path: Docker Engine + Compose plugin
- This repository (no second GitHub clone is required at install time)

Do not treat the installer as a package fetcher. If PyYAML is missing,
`deploy/install.sh` **exits** with a message. It does not apt, pip, or
fetch packages. Preinstall `python3-yaml` from your local apt source.

## Default (Compose)

```bash
sudo ./deploy/install.sh
```

Non-root (config lives at `../donna-run/config/donna.yaml` beside the repo):

```bash
./deploy/install.sh
```

The installer:

1. Checks prerequisites
2. Copies `config/donna.yaml.example` to `/etc/donna/donna.yaml` (root) or `../donna-run/config/donna.yaml` (non-root, overridable with `DONNA_RUN` / `--config`) **only if missing**
3. Generates empty secrets
4. Renders Compose env 1:1 from the YAML
5. Starts `deploy/compose.yml` (build-from-source)
6. Waits for API `/health`
7. Prints the web URL from config (`app.public_url` or `http://{app.bind}:{app.web_port}`)

It never overwrites an existing config and does not destroy volumes. It does
not auto-pull Ollama weights.

`--no-start` writes config only. `--native` skips Compose (see below).

The first Compose build may pull public base images and PyPI unless those
layers already exist locally. Mirror them first for an air-gapped host.

## Native (non-Docker)

Install Postgres, Redis, and a local S3-compatible store (MinIO or equivalent)
yourself. Point `postgres.*`, `redis.*`, `s3.*`, and `vector.*` at those
services in `donna.yaml`. Then run production processes (not a dev server).

Native listen address comes from `DONNA_CONTAINER_BIND` if set, else
`APP__BIND`, else `app.bind`, else loopback. Native never defaults to `0.0.0.0`.
The Docker install sets `DONNA_CONTAINER_BIND=0.0.0.0` inside its containers;
that is not the native default. Host publish stays `app.bind`.

```bash
export DONNA_CONFIG=/etc/donna/donna.yaml
export PYTHONPATH=packages/shared-py:packages/harness:packages/skills:packages/tools:packages/connectors:apps/api
python3 -m donna_api

export PYTHONPATH=packages/shared-py:packages/harness:packages/skills:packages/tools:packages/connectors:apps/api:apps/worker
python3 -m donna_worker
```

The web app is the Next.js app in `apps/web`. It needs Node.js (the Docker
image uses Node 22). Build it once, then start it:

```bash
cd apps/web
npm ci
npm run build
npm run start
```

`npm run start` takes its host and port from the same config as the API:
the host follows the listen-address order above (`app.bind`), and the port is
`APP__WEB_PORT`, else `PORT`, else `app.web_port`. With no config it uses
`127.0.0.1:3000`. It finds `donna.yaml` the API's way, so export
`DONNA_CONFIG` as in the API commands above (or keep `config/donna.yaml` in
the repo); if the config is missing or incomplete, it falls back to the
defaults without stopping (an incomplete file, such as one missing a section
the API requires, is ignored as a whole, including its `app.bind` and
`app.web_port`). A `donna.yaml` with a YAML syntax error stops start-up with
an error instead. It needs Python 3 with PyYAML, which the API
already needs; it prints the address it starts on. (`npm run dev` is for
development only and still uses port 3001.) It sends `/v1/` requests to
the API at `DONNA_API_ORIGIN`, default `http://127.0.0.1:8080`; this is read
when you run `npm run build`, so set it before building if your API listens
elsewhere. Only loopback or private addresses are accepted.

Systemd unit sketches can wrap the API, worker and web commands. The API port
still comes from config (`APP__API_PORT`).

## Docker-on-Ubuntu

See [install-docker.md](install-docker.md). `./deploy/install-docker.sh` is the Compose-only entry.
