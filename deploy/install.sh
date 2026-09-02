#!/usr/bin/env bash
# Ubuntu/Debian installer. Copies example config if missing (never overwrites),
# generates empty secrets, starts the default build-from-source Compose stack,
# waits for API /health, prints the web URL from config.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Live instance config lives beside the repo by default: ../donna-run
# Override with DONNA_RUN or --config PATH. Example templates stay in the repo.
RUN_ROOT="${DONNA_RUN:-$(cd "${ROOT}/.." && pwd)/donna-run}"
COMPOSE_FILE="${ROOT}/deploy/compose.yml"
EXAMPLE="${ROOT}/config/donna.yaml.example"
MODE="compose"
START=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --native) MODE="native"; shift ;;
    --compose) MODE="compose"; shift ;;
    --no-start) START=0; shift ;;
    --config)
      DONNA_CONFIG_OVERRIDE="$2"
      shift 2
      ;;
    *)
      echo "Unknown flag: $1" >&2
      echo "Usage: deploy/install.sh [--compose|--native] [--no-start] [--config PATH]" >&2
      exit 1
      ;;
  esac
done

need() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "Missing prerequisite: $1" >&2
    exit 1
  }
}

need python3

# Does not apt-get; python3-yaml must be preinstalled.
if ! python3 -c "import yaml" >/dev/null 2>&1; then
  echo "PyYAML is required. Preinstall python3-yaml (this installer does not apt-get)." >&2
  exit 1
fi

if [[ "${MODE}" == "compose" ]]; then
  need docker
  if docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
  elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
  else
    echo "Docker Compose is required for the default installer path." >&2
    exit 1
  fi
fi

if [[ -n "${DONNA_CONFIG_OVERRIDE:-}" ]]; then
  CONFIG_PATH="${DONNA_CONFIG_OVERRIDE}"
elif [[ "$(id -u)" -eq 0 ]]; then
  mkdir -p /etc/donna
  CONFIG_PATH="/etc/donna/donna.yaml"
else
  CONFIG_PATH="${RUN_ROOT}/config/donna.yaml"
fi

if [[ ! -f "${CONFIG_PATH}" ]]; then
  mkdir -p "$(dirname "${CONFIG_PATH}")"
  cp "${EXAMPLE}" "${CONFIG_PATH}"
  echo "Wrote ${CONFIG_PATH} from example (did not exist)."
else
  echo "Keeping existing ${CONFIG_PATH} (never overwrite)."
fi

python3 "${ROOT}/deploy/seed_secrets.py" --config "${CONFIG_PATH}"

ENV_FILE="$(dirname "${CONFIG_PATH}")/compose.env"
python3 "${ROOT}/deploy/render_env.py" --config "${CONFIG_PATH}" --out "${ENV_FILE}"

read_cfg() {
  python3 - "${CONFIG_PATH}" "$1" << 'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
path = sys.argv[2].split(".")
cur = cfg
for part in path:
    cur = (cur or {}).get(part)
print("" if cur is None else cur)
PY
}

BIND="$(read_cfg app.bind)"
WEB_PORT="$(read_cfg app.web_port)"
API_PORT="$(read_cfg app.api_port)"
PUBLIC_URL="$(read_cfg app.public_url)"
if [[ -z "${PUBLIC_URL}" ]]; then
  PUBLIC_URL="http://${BIND}:${WEB_PORT}"
fi
HEALTH_URL="http://${BIND}:${API_PORT}/health"

if [[ "${START}" -eq 0 ]]; then
  echo "Config only. Health URL would be ${HEALTH_URL}"
  echo "Web URL from config: ${PUBLIC_URL}"
  exit 0
fi

if [[ "${MODE}" == "native" ]]; then
  echo "Native systemd units are documented in docs/install-ubuntu.md."
  echo "P0 default is Compose. Re-run without --native or start uvicorn/worker yourself."
  echo "Web URL from config: ${PUBLIC_URL}"
  exit 0
fi

export DONNA_CONFIG_FILE="${CONFIG_PATH}"
"${COMPOSE[@]}" -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" up --build -d

echo "Waiting for ${HEALTH_URL}"
ok=0
for _ in $(seq 1 60); do
  if command -v curl >/dev/null 2>&1; then
    if curl -fsS "${HEALTH_URL}" >/dev/null; then
      ok=1
      break
    fi
  else
    if python3 - "${HEALTH_URL}" << 'PY'
import sys, urllib.request
urllib.request.urlopen(sys.argv[1], timeout=3)
PY
    then
      ok=1
      break
    fi
  fi
  sleep 2
done

if [[ "${ok}" -ne 1 ]]; then
  echo "Timed out waiting for API /health at ${HEALTH_URL}" >&2
  exit 1
fi

echo "Donna API health is ok."
echo "Web URL from config: ${PUBLIC_URL}"
