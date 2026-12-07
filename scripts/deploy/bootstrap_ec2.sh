#!/usr/bin/env bash
# ==============================================================================
# AI Invoice Auditor — One-Time Secure EC2 Bootstrap Script
# ==============================================================================
# Installs the privileged deployment entrypoint, static configuration, and
# durable state directories under root-owned system paths so unprivileged users
# cannot tamper with SSM deployment scripts or active configuration.
#
# Run as root (e.g. `sudo bash bootstrap_ec2.sh`) inside a directory containing
# `deploy.sh` (or pass `--source-script /path/to/deploy.sh`).
# ==============================================================================

set -euo pipefail
umask 027

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_DEPLOY_SCRIPT="${SCRIPT_DIR}/deploy.sh"
DEPLOY_DIR="/home/ubuntu/ai-invoice-auditor"
COMPOSE_PROJECT_NAME="ai-invoice-auditor"

OPT_ROOT="/opt/ai-invoice-auditor"
BIN_DIR="${OPT_ROOT}/bin"
ETC_OPT_DIR="${OPT_ROOT}/etc"
TRUSTED_ETC_DIR="/etc/ai-invoice-auditor"
STATE_ROOT="/var/lib/ai-invoice-auditor"
STATE_DIR="${STATE_ROOT}/deploy"
SNAPSHOTS_DIR="${STATE_DIR}/snapshots"

APP_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app"
LITELLM_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source-script)
      SOURCE_DEPLOY_SCRIPT="${2:-}"
      shift 2
      ;;
    --deploy-dir)
      DEPLOY_DIR="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "ERROR: bootstrap_ec2.sh must be run as root (use sudo)." >&2
  exit 1
fi

if [[ ! -f "$SOURCE_DEPLOY_SCRIPT" ]]; then
  echo "ERROR: Source deployment script not found: $SOURCE_DEPLOY_SCRIPT" >&2
  exit 1
fi

if [[ ! -d "$DEPLOY_DIR" || -L "$DEPLOY_DIR" ]]; then
  echo "ERROR: Deployment directory missing or symlinked: $DEPLOY_DIR" >&2
  exit 1
fi

if [[ ! -f "${DEPLOY_DIR}/.env" || -L "${DEPLOY_DIR}/.env" ]]; then
  echo "ERROR: Missing or symlinked ${DEPLOY_DIR}/.env" >&2
  exit 1
fi

if [[ ! -f "${DEPLOY_DIR}/docker-compose.deploy.yml" || -L "${DEPLOY_DIR}/docker-compose.deploy.yml" ]]; then
  echo "ERROR: Missing or symlinked ${DEPLOY_DIR}/docker-compose.deploy.yml" >&2
  exit 1
fi

echo "[1/6] Creating root-owned system directories..."
install -d -m 0755 -o root -g root \
  "$OPT_ROOT" \
  "$BIN_DIR" \
  "$ETC_OPT_DIR" \
  "$TRUSTED_ETC_DIR" \
  "$STATE_ROOT" \
  "$STATE_DIR" \
  "$SNAPSHOTS_DIR"

echo "[2/6] Installing privileged deployment entrypoint (${BIN_DIR}/deploy.sh)..."
install -m 0755 -o root -g root "$SOURCE_DEPLOY_SCRIPT" "${BIN_DIR}/deploy.sh"

echo "[3/6] Writing trusted static deployment config (${ETC_OPT_DIR}/deploy.conf)..."
cat >"${ETC_OPT_DIR}/deploy.conf" <<EOF
COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME}
DEPLOY_DIR=${DEPLOY_DIR}
STATE_DIR=${STATE_DIR}
TRUSTED_COMPOSE_FILE=${TRUSTED_ETC_DIR}/docker-compose.deploy.yml
MIN_FREE_DISK_MB=2048
PULL_TIMEOUT_SECONDS=300
COMPOSE_UP_TIMEOUT_SECONDS=300
HEALTH_TIMEOUT_SECONDS=180
HEALTH_POLL_INTERVAL_SECONDS=5
LOCK_WAIT_SECONDS=5
SMOKE_TIMEOUT_SECONDS=5
EOF
chown root:root "${ETC_OPT_DIR}/deploy.conf"
chmod 0644 "${ETC_OPT_DIR}/deploy.conf"

echo "[4/6] Securing trusted Compose configuration and PostgreSQL init permissions..."
if [[ ! -f "${TRUSTED_ETC_DIR}/docker-compose.deploy.yml" ]]; then
  install -m 0644 -o root -g root "${DEPLOY_DIR}/docker-compose.deploy.yml" "${TRUSTED_ETC_DIR}/docker-compose.deploy.yml"
fi

if [[ -d "${DEPLOY_DIR}/database/init" ]]; then
  chmod 0755 "${DEPLOY_DIR}/database" "${DEPLOY_DIR}/database/init"
  chmod 0644 "${DEPLOY_DIR}/database/init/"*.sql 2>/dev/null || true
fi

# Ensure .env is not group/world writable or world readable
chmod 0600 "${DEPLOY_DIR}/.env" 2>/dev/null || true

echo "[5/6] Checking GHCR authentication and capturing running baseline metadata..."
if [[ ! -f /root/.docker/config.json ]] && [[ -f /home/ubuntu/.docker/config.json ]]; then
  echo "INFO: Copying existing Docker GHCR credentials from /home/ubuntu/.docker/config.json to /root/.docker/config.json..."
  install -d -m 0700 -o root -g root /root/.docker
  install -m 0600 -o root -g root /home/ubuntu/.docker/config.json /root/.docker/config.json
fi

if [[ ! -f "${STATE_DIR}/current.json" ]]; then
  app_img_id="$(docker inspect --format '{{.Image}}' agent-orchestrator 2>/dev/null || true)"
  litellm_img_id="$(docker inspect --format '{{.Image}}' litellm 2>/dev/null || true)"

  if [[ -n "$app_img_id" && -n "$litellm_img_id" ]]; then
    app_digest="$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$app_img_id" | awk -F@ '/ai-invoice-auditor-app@sha256:/ {print $2; exit}')"
    litellm_digest="$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$litellm_img_id" | awk -F@ '/ai-invoice-auditor-litellm@sha256:/ {print $2; exit}')"
    base_sha="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$app_img_id" 2>/dev/null || true)"
    if [[ ! "$base_sha" =~ ^[0-9a-f]{40}$ ]]; then
      base_sha="0000000000000000000000000000000000000000"
    fi

    if [[ "$app_digest" =~ ^sha256:[0-9a-f]{64}$ && "$litellm_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
      snap_id="baseline-${app_digest:7:12}"
      install -d -m 0755 -o root -g root "${SNAPSHOTS_DIR}/${snap_id}"
      install -m 0644 -o root -g root "${TRUSTED_ETC_DIR}/docker-compose.deploy.yml" "${SNAPSHOTS_DIR}/${snap_id}/docker-compose.deploy.yml"
      compose_hash="$(sha256sum "${SNAPSHOTS_DIR}/${snap_id}/docker-compose.deploy.yml" | awk '{print $1}')"

      python3 - "${STATE_DIR}/current.json" "$base_sha" "$APP_IMAGE_REPO" "$LITELLM_IMAGE_REPO" "$app_digest" "$litellm_digest" "$snap_id" "$compose_hash" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" <<'PY'
import json, sys
out, sha, app_r, lit_r, app_d, lit_d, snap, chash, ts = sys.argv[1:10]
payload = {
    "release_sha": sha,
    "app_digest": app_d,
    "litellm_digest": lit_d,
    "app_image_ref": f"{app_r}@{app_d}",
    "litellm_image_ref": f"{lit_r}@{lit_d}",
    "release_seq": 0,
    "deploy_mode": "baseline",
    "snapshot_id": snap,
    "compose_sha256": chash,
    "deployed_at": ts,
}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
      chown root:root "${STATE_DIR}/current.json"
      chmod 0644 "${STATE_DIR}/current.json"
      echo "Captured running baseline in ${STATE_DIR}/current.json (sha=${base_sha})."
    else
      echo "WARN: Could not extract both RepoDigests from running containers; baseline will be captured on first deploy.sh run."
    fi
  else
    echo "WARN: Running containers not detected; baseline will be captured on first deploy.sh run."
  fi
fi

echo "[6/6] Verifying installation permissions..."
ls -ld "$OPT_ROOT" "$BIN_DIR" "$ETC_OPT_DIR" "$TRUSTED_ETC_DIR" "$STATE_DIR"
ls -l "${BIN_DIR}/deploy.sh" "${ETC_OPT_DIR}/deploy.conf" "${TRUSTED_ETC_DIR}/docker-compose.deploy.yml"
echo "EC2 bootstrap completed successfully."
