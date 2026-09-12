# Install with Docker Compose

**Default:** build from source with `deploy/compose.yml`.

**Optional, non-default:** `deploy/compose.pull.yml` uses already-loaded
`donna-web`, `donna-api`, and `donna-worker` images. It is not the default
installer path.

## Bind split

- Host publish: `APP__BIND` from `app.bind`, default `127.0.0.1`.
- In-container overlay: `DONNA_CONTAINER_BIND=0.0.0.0` so the process
  accepts Docker-network traffic. That is not the native default.

## Build from source (default)

```bash
./deploy/install-docker.sh
```

Or without the installer, after copying the example into the sibling runtime dir:

mkdir -p ../donna-run/config
cp -n config/donna.yaml.example ../donna-run/config/donna.yaml
python3 deploy/seed_secrets.py --config ../donna-run/config/donna.yaml
python3 deploy/render_env.py --config ../donna-run/config/donna.yaml --out ../donna-run/config/compose.env
export DONNA_CONFIG_FILE="$PWD/../donna-run/config/donna.yaml"
docker compose -f deploy/compose.yml --env-file ../donna-run/config/compose.env config
docker compose -f deploy/compose.yml --env-file ../donna-run/config/compose.env up --build -d

The first `up --build` may pull public base images and PyPI unless those
layers already exist locally. Mirror them first for an air-gapped host. Do
not clone GitHub at build time.

## Optional pull file

```bash
./deploy/install-docker.sh --pull
```

This does not build. Load the three application images into the local engine
first.

## Validate Compose

```bash
docker compose -f deploy/compose.yml config
```

## Open the UI

After a healthy stack, open **http://127.0.0.1:3000** (or `APP__BIND` / `APP__WEB_PORT`). The `web` image is Next.js from `apps/web-next` — no separate Node process on the host.

## LAN publish overlay (optional)

LAN host publish (web+api only; default remains loopback): `./deploy/install-docker.sh --overlay deploy/compose.lan.yml.example` (same `--overlay` on `./deploy/update-docker.sh`; repeatable; absolute or relative path). With an overlay, installers still health-check on loopback and note that `Web URL from config` may remain loopback until `app.public_url` is `http://<lan-host>:3000`.

## App-only refresh (existing stack)

After a full install, rebuild and recreate only **web**, **api**, and **worker**
without touching postgres/redis/minio/qdrant or data volumes:

```bash
./deploy/update-docker.sh
```

Requires an existing instance config (`donna.yaml`) and the Compose network
`donna_default` from a prior `./deploy/install-docker.sh` run. Use the full
installer for first-time setup; use `update-docker.sh` when you only need to
refresh the application containers.

