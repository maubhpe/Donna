#!/usr/bin/env bash
# Docker-on-Ubuntu (or any Docker host) installer. Default: build-from-source.
# Pass --pull to use deploy/compose.pull.yml (optional, non-default).
# Pass --overlay PATH (repeatable) for extra compose files after the base.
set -Eeuo pipefail
# Never exit silently: name the line that stopped the script (set -e / pipefail / nounset).
trap 'rc=$?; echo "install-docker.sh: stopped at line ${LINENO} (exit ${rc})" >&2' ERR

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Live instance config lives beside the repo by default: ../donna-run
# Override with DONNA_RUN or --config PATH. Example templates stay in the repo.
RUN_ROOT="${DONNA_RUN:-$(cd "${ROOT}/.." && pwd)/donna-run}"
FILE="${ROOT}/deploy/compose.yml"
EXAMPLE="${ROOT}/config/donna.yaml.example"
START=1
OVERLAYS=()

usage() {
  echo "Usage: deploy/install-docker.sh [--from-source|--pull] [--no-start] [--config PATH] [--overlay PATH]..." >&2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pull) FILE="${ROOT}/deploy/compose.pull.yml"; shift ;;
    --from-source) FILE="${ROOT}/deploy/compose.yml"; shift ;;
    --no-start) START=0; shift ;;
    --config)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "--config requires PATH" >&2
        usage
        exit 1
      fi
      DONNA_CONFIG_OVERRIDE="$2"
      shift 2
      ;;
    --overlay)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "--overlay requires PATH" >&2
        usage
        exit 1
      fi
      OVERLAYS+=("$2")
      shift 2
      ;;
    *)
      echo "Unknown flag: $1" >&2
      usage
      exit 1
      ;;
  esac
done

for ov in ${OVERLAYS[@]+"${OVERLAYS[@]}"}; do
  if [[ ! -f "${ov}" ]]; then
    echo "Overlay not found: ${ov}" >&2
    exit 1
  fi
done

command -v docker >/dev/null 2>&1 || { echo "docker is required" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required" >&2; exit 1; }
python3 -c "import yaml" >/dev/null 2>&1 || { echo "python3-yaml is required" >&2; exit 1; }

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo "Docker Compose is required" >&2
  exit 1
fi

if [[ -n "${DONNA_CONFIG_OVERRIDE:-}" ]]; then
  CONFIG_PATH="${DONNA_CONFIG_OVERRIDE}"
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
# Single version source: docs/internal/VERSION. Fail before build on any drift.
python3 "${ROOT}/deploy/version_sync.py" --check
DONNA_VERSION="$(tr -d '[:space:]' < "${ROOT}/docs/internal/VERSION")"
# No app.image_tag in config -> no APP__IMAGE_TAG line; grep exits 1, which must not stop the script.
CFG_TAG="$( { grep -E '^APP__IMAGE_TAG=' "${ENV_FILE}" || true; } | cut -d= -f2-)"
if [[ -n "${CFG_TAG}" && "${CFG_TAG}" != "${DONNA_VERSION}" ]]; then
  echo "Note: ${CONFIG_PATH} app.image_tag=${CFG_TAG} overrides Donna ${DONNA_VERSION}; images will be tagged ${CFG_TAG}."
fi

read_cfg() {
  python3 - "${CONFIG_PATH}" "$1" << 'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
path = sys.argv[2].split(".")
cur = cfg
for part in path:
    cur = cur.get(part) if isinstance(cur, dict) else None
print("" if cur is None else cur)
PY
}

BIND="$(read_cfg app.bind)"
WEB_PORT="$(read_cfg app.web_port)"
API_PORT="$(read_cfg app.api_port)"
PUBLIC_URL="$(read_cfg app.public_url)"
# Same defaults as compose.yml when the config leaves these out.
BIND="${BIND:-127.0.0.1}"
WEB_PORT="${WEB_PORT:-3000}"
API_PORT="${API_PORT:-8080}"
if [[ -z "${PUBLIC_URL}" ]]; then
  PUBLIC_URL="http://${BIND}:${WEB_PORT}"
fi
HEALTH_URL="http://${BIND}:${API_PORT}/health"

COMPOSE_FILES=(-f "${FILE}")
for ov in ${OVERLAYS[@]+"${OVERLAYS[@]}"}; do
  COMPOSE_FILES+=(-f "${ov}")
done

print_overlay_url_note() {
  # When --overlay was used, host publish may be LAN (e.g. 0.0.0.0) while
  # app.bind / app.public_url still describe loopback. Health stays on loopback.
  if [[ ${#OVERLAYS[@]} -eq 0 ]]; then
    return 0
  fi
  echo "Host publish is LAN/overlay (compose -f after base), not app.bind:"
  for ov in ${OVERLAYS[@]+"${OVERLAYS[@]}"}; do
    echo "  overlay: ${ov}"
  done
  echo "Sample deploy/compose.lan.yml.example republishes web 0.0.0.0:3000 and api 0.0.0.0:8080 (other overlays may differ)."
  echo "Set app.public_url to http://<lan-host>:${WEB_PORT} for a LAN Web URL (config may still be loopback)."
}

if [[ "${START}" -eq 0 ]]; then
  print_overlay_url_note
  if [[ ${#OVERLAYS[@]} -gt 0 ]]; then
    echo "Config only. Web URL from config (may still be loopback until app.public_url is set): ${PUBLIC_URL}"
  else
    echo "Config only. Web URL from config: ${PUBLIC_URL}"
  fi
  exit 0
fi

export DONNA_CONFIG_FILE="${CONFIG_PATH}"
if [[ "${FILE}" == *compose.pull.yml ]]; then
  "${COMPOSE[@]}" "${COMPOSE_FILES[@]}" --env-file "${ENV_FILE}" up -d
else
  "${COMPOSE[@]}" "${COMPOSE_FILES[@]}" --env-file "${ENV_FILE}" up --build -d
fi

echo "Waiting for ${HEALTH_URL}"
ok=0
for _ in $(seq 1 60); do
  if python3 - "${HEALTH_URL}" << 'PY'
import sys, urllib.request
urllib.request.urlopen(sys.argv[1], timeout=3)
PY
  then
    ok=1
    break
  fi
  sleep 2
done

if [[ "${ok}" -ne 1 ]]; then
  echo "Timed out waiting for API /health at ${HEALTH_URL}" >&2
  exit 1
fi

echo "Donna API health is ok."
print_overlay_url_note
if [[ ${#OVERLAYS[@]} -gt 0 ]]; then
  echo "Web URL from config (may still be loopback until app.public_url is set): ${PUBLIC_URL}"
else
  echo "Web URL from config: ${PUBLIC_URL}"
fi
