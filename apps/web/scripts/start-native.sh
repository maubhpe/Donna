#!/bin/sh
# Native (non-Docker) start for the Donna web app: `npm run start` runs this.
#
# Host and port come from the same config as the API, exactly as the old native web app did
# (donna_web before 0.5.9):
#   host: donna_shared.config.listen_host() — DONNA_CONTAINER_BIND, then APP__BIND /
#         DONNA_APP__BIND, then app.bind in donna.yaml, then 127.0.0.1
#   port: APP__WEB_PORT, then PORT, then app.web_port, then 3000
# donna.yaml is found the API's way: DONNA_CONFIG, else config/donna.yaml under the repo root
# (this script runs the lookup from the repo root). No config, or a config that does not load,
# falls back to 127.0.0.1:3000, the same as the API and the old web app.
# Python 3 with PyYAML (already required for the API) is needed; without it this stops with a
# clear message. Docker does not use this script (Dockerfile.web runs `next start` itself).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
WEB=$(cd "$HERE/.." && pwd)
REPO=$(cd "$WEB/../.." && pwd)
PY=${DONNA_PYTHON:-python3}

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "start-native: $PY not found. Install Python 3 (with PyYAML), or set DONNA_PYTHON." >&2
  exit 1
fi

LISTEN=$(cd "$REPO" && PYTHONPATH="$REPO/packages/shared-py${PYTHONPATH:+:$PYTHONPATH}" "$PY" - <<'PYEOF'
import os
import sys

try:
    from donna_shared.config import ConfigError, listen_host, load_config
except Exception as exc:  # donna_shared or PyYAML missing
    sys.stderr.write(f"start-native: cannot load Donna config code ({exc}). Is PyYAML installed?\n")
    sys.exit(1)

try:
    cfg = load_config()
except ConfigError:
    cfg = {}
host = listen_host(cfg)
app_cfg = cfg.get("app") or {}
port = int(os.environ.get("APP__WEB_PORT") or os.environ.get("PORT") or app_cfg.get("web_port") or 3000)
print(host, port)
PYEOF
) || exit 1

HOST=${LISTEN% *}
PORT_N=${LISTEN##* }

if [ -x "$WEB/node_modules/.bin/next" ]; then
  NEXT="$WEB/node_modules/.bin/next"
else
  echo "start-native: $WEB/node_modules/.bin/next not found. Run npm ci in apps/web first." >&2
  exit 1
fi

cd "$WEB"
echo "start-native: next start on $HOST:$PORT_N"
exec "$NEXT" start --hostname "$HOST" --port "$PORT_N"
