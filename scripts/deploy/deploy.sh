#!/usr/bin/env bash
# ==============================================================================
# AI Invoice Auditor — Production Continuous Deployment & Automatic Rollback
# ==============================================================================
# Executed on EC2 via the restricted AWS SSM document
# `AIInvoiceAuditor-DeployRelease` using digest-pinned GHCR images.
#
# Security & Durability Guarantees:
#   - Validates release SHA, immutable @sha256: digests, and GHCR repositories.
#   - Never `source`s `.env`, never prints secrets, never overwrites secrets.
#   - Never builds images on EC2 and never executes `docker compose down -v`.
#   - Uses `flock` for exclusive server-side concurrency protection.
#   - Captures actual running baseline digests/Compose before mutating state.
#   - Extracts & validates `docker-compose.deploy.yml` from the signed/scanned
#     digest-pinned app image before applying changes.
#   - Automatically rolls back to prior known-good images and compatible
#     Compose config on failure, while exiting non-zero to report failure.
# ==============================================================================

set -euo pipefail
umask 027

if [[ "$(id -u)" -eq 0 && "${DEPLOY_ALLOW_TEST_OVERRIDES:-0}" != "1" ]]; then
  export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
fi

# ------------------------------------------------------------------------------
# Defaults (overridable via trusted deploy.conf, or env in test mode)
# ------------------------------------------------------------------------------
DEFAULT_CONFIG_FILE="/opt/ai-invoice-auditor/etc/deploy.conf"
if [[ "${DEPLOY_ALLOW_TEST_OVERRIDES:-0}" == "1" && -n "${DEPLOY_CONFIG_FILE:-}" ]]; then
  CONFIG_FILE="${DEPLOY_CONFIG_FILE}"
else
  CONFIG_FILE="${DEFAULT_CONFIG_FILE}"
fi

COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-ai-invoice-auditor}"
DEPLOY_DIR="${DEPLOY_DIR:-/home/ubuntu/ai-invoice-auditor}"
STATE_DIR="${STATE_DIR:-/var/lib/ai-invoice-auditor/deploy}"
TRUSTED_COMPOSE_FILE="${TRUSTED_COMPOSE_FILE:-/etc/ai-invoice-auditor/docker-compose.deploy.yml}"
APP_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app"
LITELLM_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm"
MIN_FREE_DISK_MB="${MIN_FREE_DISK_MB:-2048}"
PULL_TIMEOUT_SECONDS="${PULL_TIMEOUT_SECONDS:-300}"
COMPOSE_UP_TIMEOUT_SECONDS="${COMPOSE_UP_TIMEOUT_SECONDS:-300}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-180}"
HEALTH_POLL_INTERVAL_SECONDS="${HEALTH_POLL_INTERVAL_SECONDS:-5}"
LOCK_WAIT_SECONDS="${LOCK_WAIT_SECONDS:-5}"
SMOKE_TIMEOUT_SECONDS="${SMOKE_TIMEOUT_SECONDS:-5}"

EXPECTED_SERVICES=(
  "postgres"
  "redis"
  "qdrant"
  "litellm"
  "mock-erp"
  "document-mcp"
  "translation-mcp"
  "validation-erp-mcp"
  "rag-mcp"
  "reporting-audit-mcp"
  "translation-agent"
  "business-validation-agent"
  "reporting-agent"
  "agent-orchestrator"
  "streamlit-ui"
)

EXPECTED_VOLUMES=(
  "postgres_data"
  "qdrant_data"
  "redis_data"
  "app_storage"
)

# ------------------------------------------------------------------------------
# Logging Helpers (never log secrets)
# ------------------------------------------------------------------------------
log_ts() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

log_info() {
  printf '[%s] [INFO] %s\n' "$(log_ts)" "$*"
}

log_warn() {
  printf '[%s] [WARN] %s\n' "$(log_ts)" "$*" >&2
}

log_error() {
  printf '[%s] [ERROR] %s\n' "$(log_ts)" "$*" >&2
}

# ------------------------------------------------------------------------------
# Safely Load Trusted Static Config (key=value parser, never source/eval)
# ------------------------------------------------------------------------------
load_trusted_config() {
  local cfg="$1"
  [[ -f "$cfg" ]] || return 0
  if [[ -L "$cfg" ]]; then
    log_error "Refusing symlinked configuration file: $cfg"
    exit 2
  fi
  while IFS= read -r raw_line || [[ -n "$raw_line" ]]; do
    local line
    line="${raw_line#"${raw_line%%[![:space:]]*}"}"
    [[ -z "$line" || "${line:0:1}" == "#" ]] && continue
    if [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]]; then
      local key="${BASH_REMATCH[1]}"
      local val="${BASH_REMATCH[2]}"
      val="${val%\"}"
      val="${val#\"}"
      val="${val%\'}"
      val="${val#\'}"
      case "$key" in
        COMPOSE_PROJECT_NAME) COMPOSE_PROJECT_NAME="$val" ;;
        DEPLOY_DIR) DEPLOY_DIR="$val" ;;
        STATE_DIR) STATE_DIR="$val" ;;
        TRUSTED_COMPOSE_FILE) TRUSTED_COMPOSE_FILE="$val" ;;
        MIN_FREE_DISK_MB) MIN_FREE_DISK_MB="$val" ;;
        PULL_TIMEOUT_SECONDS) PULL_TIMEOUT_SECONDS="$val" ;;
        COMPOSE_UP_TIMEOUT_SECONDS) COMPOSE_UP_TIMEOUT_SECONDS="$val" ;;
        HEALTH_TIMEOUT_SECONDS) HEALTH_TIMEOUT_SECONDS="$val" ;;
        HEALTH_POLL_INTERVAL_SECONDS) HEALTH_POLL_INTERVAL_SECONDS="$val" ;;
        LOCK_WAIT_SECONDS) LOCK_WAIT_SECONDS="$val" ;;
        SMOKE_TIMEOUT_SECONDS) SMOKE_TIMEOUT_SECONDS="$val" ;;
        *)
          log_warn "Ignoring unrecognized key in $cfg: $key"
          ;;
      esac
    fi
  done <"$cfg"
}

# ------------------------------------------------------------------------------
# Argument Parsing & Strict Validation
# ------------------------------------------------------------------------------
RELEASE_SHA="${SSM_ReleaseSha:-}"
APP_DIGEST="${SSM_AppImageDigest:-}"
LITELLM_DIGEST="${SSM_LitellmImageDigest:-}"
RELEASE_SEQ="${SSM_ReleaseSeq:-0}"
DEPLOY_MODE="${SSM_DeployMode:-auto}"

usage() {
  cat <<'EOF'
Usage: deploy.sh --release-sha <40-hex> --app-digest <sha256:64-hex> --litellm-digest <sha256:64-hex> [--release-seq <int>] [--mode <auto|manual>]
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --release-sha)
      RELEASE_SHA="${2:-}"
      shift 2
      ;;
    --app-digest)
      APP_DIGEST="${2:-}"
      shift 2
      ;;
    --litellm-digest)
      LITELLM_DIGEST="${2:-}"
      shift 2
      ;;
    --release-seq)
      RELEASE_SEQ="${2:-0}"
      shift 2
      ;;
    --mode)
      DEPLOY_MODE="${2:-auto}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log_error "Unknown argument: $1"
      usage >&2
      exit 2
      ;;
  esac
done

load_trusted_config "$CONFIG_FILE"

validate_inputs() {
  if [[ ! "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ ]]; then
    log_error "Invalid release SHA (expected 40 lowercase hex chars): '${RELEASE_SHA}'"
    exit 2
  fi
  if [[ ! "$APP_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    log_error "Invalid app image digest (expected sha256:<64-hex>): '${APP_DIGEST}'"
    exit 2
  fi
  if [[ ! "$LITELLM_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    log_error "Invalid litellm image digest (expected sha256:<64-hex>): '${LITELLM_DIGEST}'"
    exit 2
  fi
  if [[ ! "$RELEASE_SEQ" =~ ^[0-9]{1,10}$ ]]; then
    log_error "Invalid release sequence (expected integer): '${RELEASE_SEQ}'"
    exit 2
  fi
  if [[ ! "$DEPLOY_MODE" =~ ^(auto|manual)$ ]]; then
    log_error "Invalid deploy mode (expected auto|manual): '${DEPLOY_MODE}'"
    exit 2
  fi
  if [[ ! "$APP_IMAGE_REPO" =~ ^ghcr\.io/utkarsh-95-byte/ai-invoice-auditor-app$ ]]; then
    log_error "Unexpected app image repository: ${APP_IMAGE_REPO}"
    exit 2
  fi
  if [[ ! "$LITELLM_IMAGE_REPO" =~ ^ghcr\.io/utkarsh-95-byte/ai-invoice-auditor-litellm$ ]]; then
    log_error "Unexpected litellm image repository: ${LITELLM_IMAGE_REPO}"
    exit 2
  fi
  if [[ ! "$COMPOSE_PROJECT_NAME" =~ ^[a-z0-9][a-z0-9_-]*$ ]]; then
    log_error "Invalid Compose project name: ${COMPOSE_PROJECT_NAME}"
    exit 2
  fi
}

validate_inputs

APP_IMAGE_REF="${APP_IMAGE_REPO}@${APP_DIGEST}"
LITELLM_IMAGE_REF="${LITELLM_IMAGE_REPO}@${LITELLM_DIGEST}"

ENV_FILE="${DEPLOY_DIR}/.env"
HOST_COMPOSE_FILE="${DEPLOY_DIR}/docker-compose.deploy.yml"
CURRENT_FILE="${STATE_DIR}/current.json"
PREVIOUS_FILE="${STATE_DIR}/previous.json"
IN_PROGRESS_FILE="${STATE_DIR}/in_progress.json"
HISTORY_FILE="${STATE_DIR}/history.jsonl"
SNAPSHOTS_DIR="${STATE_DIR}/snapshots"
LOCK_FILE="${STATE_DIR}/deploy.lock"
ENV_BACKUP_FILE="${STATE_DIR}/env.pre_deploy.bak"

# ------------------------------------------------------------------------------
# Temporary Workspace Cleanup
# ------------------------------------------------------------------------------
WORK_TMP_DIR=""
cleanup_tmp() {
  if [[ -n "$WORK_TMP_DIR" && -d "$WORK_TMP_DIR" ]]; then
    rm -rf "$WORK_TMP_DIR"
  fi
}
trap cleanup_tmp EXIT

# ------------------------------------------------------------------------------
# Path Safety & Prerequisite Checks
# ------------------------------------------------------------------------------
ensure_safe_paths() {
  if [[ ! -d "$DEPLOY_DIR" || -L "$DEPLOY_DIR" ]]; then
    log_error "Deployment directory missing or is a symlink: $DEPLOY_DIR"
    exit 2
  fi
  if [[ ! -f "$ENV_FILE" || -L "$ENV_FILE" ]]; then
    log_error "Server .env missing or is a symlink: $ENV_FILE"
    exit 2
  fi
  if [[ -L "$STATE_DIR" ]]; then
    log_error "State directory must not be a symlink: $STATE_DIR"
    exit 2
  fi
  mkdir -p "$STATE_DIR" "$SNAPSHOTS_DIR" "$(dirname "$TRUSTED_COMPOSE_FILE")"
  if [[ -L "$TRUSTED_COMPOSE_FILE" ]]; then
    log_error "Trusted Compose file must not be a symlink: $TRUSTED_COMPOSE_FILE"
    exit 2
  fi
  if [[ -L "$HOST_COMPOSE_FILE" ]]; then
    log_error "Host Compose file must not be a symlink: $HOST_COMPOSE_FILE"
    exit 2
  fi
  if ! command -v docker >/dev/null 2>&1; then
    log_error "docker CLI not found in PATH"
    exit 2
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    log_error "python3 not found in PATH"
    exit 2
  fi
  if ! command -v curl >/dev/null 2>&1; then
    log_error "curl not found in PATH"
    exit 2
  fi
}

# ------------------------------------------------------------------------------
# Safely Parse & Atomically Update Non-Secret Image Keys in .env
# ------------------------------------------------------------------------------
read_env_value() {
  local key="$1"
  local default_val="${2:-}"
  python3 - "$ENV_FILE" "$key" "$default_val" <<'PY'
import sys

env_path, target_key, default_val = sys.argv[1], sys.argv[2], sys.argv[3]
found = default_val
with open(env_path, "r", encoding="utf-8") as fh:
    for raw in fh:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == target_key:
            v = v.strip()
            if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                v = v[1:-1]
            found = v
print(found)
PY
}

update_env_image_refs() {
  local target_env="$1"
  local sha="$2"
  local app_ref="$3"
  local litellm_ref="$4"

  python3 - "$target_env" "$sha" "$APP_IMAGE_REPO" "$LITELLM_IMAGE_REPO" "$app_ref" "$litellm_ref" <<'PY'
import os
import stat
import sys

env_path, sha, app_repo, litellm_repo, app_ref, litellm_ref = sys.argv[1:7]
updates = {
    "IMAGE_TAG": sha,
    "APP_IMAGE": app_repo,
    "LITELLM_IMAGE": litellm_repo,
    "APP_IMAGE_REF": app_ref,
    "LITELLM_IMAGE_REF": litellm_ref,
}
seen = set()
out_lines = []

st = os.stat(env_path)
with open(env_path, "r", encoding="utf-8") as fh:
    for raw in fh:
        stripped = raw.lstrip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _ = stripped.split("=", 1)
            k = k.strip()
            if k in updates:
                out_lines.append(f"{k}={updates[k]}\n")
                seen.add(k)
                continue
        out_lines.append(raw if raw.endswith("\n") else raw + "\n")

missing = [k for k in ("IMAGE_TAG", "APP_IMAGE", "LITELLM_IMAGE", "APP_IMAGE_REF", "LITELLM_IMAGE_REF") if k not in seen]
if missing:
    if out_lines and not out_lines[-1].endswith("\n"):
        out_lines[-1] += "\n"
    out_lines.append("# Pinned release image references (managed by deploy.sh)\n")
    for k in missing:
        out_lines.append(f"{k}={updates[k]}\n")

tmp_path = f"{env_path}.tmp.{os.getpid()}"
fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IMODE(st.st_mode))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.writelines(out_lines)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.chown(tmp_path, st.st_uid, st.st_gid)
    except PermissionError:
        pass
    os.replace(tmp_path, env_path)
except Exception:
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)
    raise
PY
}

# ------------------------------------------------------------------------------
# JSON Metadata Helpers
# ------------------------------------------------------------------------------
json_get() {
  local json_file="$1"
  local field="$2"
  local default_val="${3:-}"
  python3 - "$json_file" "$field" "$default_val" <<'PY'
import json, sys

path, field, default = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    cur = data
    for part in field.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            cur = None
            break
    print(default if cur is None else cur)
except Exception:
    print(default)
PY
}

write_release_json() {
  local out_file="$1"
  local release_sha="$2"
  local app_digest="$3"
  local litellm_digest="$4"
  local release_seq="$5"
  local deploy_mode="$6"
  local snapshot_id="$7"
  local compose_sha256="$8"
  local deployed_at="$9"

  python3 - "$out_file" "$release_sha" "$APP_IMAGE_REPO" "$LITELLM_IMAGE_REPO" \
    "$app_digest" "$litellm_digest" "$release_seq" "$deploy_mode" "$snapshot_id" "$compose_sha256" "$deployed_at" <<'PY'
import json, os, sys

(
    out_file,
    release_sha,
    app_repo,
    litellm_repo,
    app_digest,
    litellm_digest,
    release_seq,
    deploy_mode,
    snapshot_id,
    compose_sha256,
    deployed_at,
) = sys.argv[1:12]

payload = {
    "release_sha": release_sha,
    "app_digest": app_digest,
    "litellm_digest": litellm_digest,
    "app_image_ref": f"{app_repo}@{app_digest}",
    "litellm_image_ref": f"{litellm_repo}@{litellm_digest}",
    "release_seq": int(release_seq),
    "deploy_mode": deploy_mode,
    "snapshot_id": snapshot_id,
    "compose_sha256": compose_sha256,
    "deployed_at": deployed_at,
}
tmp = f"{out_file}.tmp.{os.getpid()}"
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, sort_keys=True)
    fh.write("\n")
    fh.flush()
    os.fsync(fh.fileno())
os.replace(tmp, out_file)
PY
}

append_history() {
  local event="$1"
  local target_sha="$2"
  local app_digest="$3"
  local litellm_digest="$4"
  local detail="$5"

  python3 - "$HISTORY_FILE" "$event" "$target_sha" "$app_digest" "$litellm_digest" "$RELEASE_SEQ" "$DEPLOY_MODE" "$detail" "$(log_ts)" <<'PY'
import json, sys

history_file, event, sha, app_d, litellm_d, seq, mode, detail, ts = sys.argv[1:10]
entry = {
    "timestamp": ts,
    "event": event,
    "release_sha": sha,
    "app_digest": app_d,
    "litellm_digest": litellm_d,
    "release_seq": int(seq),
    "deploy_mode": mode,
    "detail": detail,
}
with open(history_file, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(entry, sort_keys=True) + "\n")
PY
}

# ------------------------------------------------------------------------------
# Inspect Running Container Digest & OCI Revision (For Baseline / First Deploy)
# ------------------------------------------------------------------------------
inspect_running_image_info() {
  local container_name="$1"
  local expected_repo="$2"

  local img_id
  img_id="$(docker inspect --format '{{.Image}}' "$container_name" 2>/dev/null || true)"
  if [[ -z "$img_id" ]]; then
    return 1
  fi

  local repo_digests
  repo_digests="$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$img_id" 2>/dev/null || true)"
  local digest=""
  while IFS= read -r rd; do
    if [[ "$rd" == "${expected_repo}@sha256:"* ]]; then
      digest="${rd#"${expected_repo}@"}"
      break
    fi
  done <<<"$repo_digests"

  if [[ -z "$digest" ]]; then
    while IFS= read -r rd; do
      if [[ "$rd" =~ @(sha256:[0-9a-f]{64})$ ]]; then
        digest="${BASH_REMATCH[1]}"
        break
      fi
    done <<<"$repo_digests"
  fi

  local rev
  rev="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$img_id" 2>/dev/null || true)"
  if [[ ! "$rev" =~ ^[0-9a-f]{40}$ ]]; then
    rev=""
  fi

  printf '%s|%s\n' "$digest" "$rev"
}

capture_initial_baseline() {
  log_info "Capturing baseline from currently running containers (first Phase 5 deployment)..."

  local app_info litellm_info
  app_info="$(inspect_running_image_info "agent-orchestrator" "$APP_IMAGE_REPO" || true)"
  litellm_info="$(inspect_running_image_info "litellm" "$LITELLM_IMAGE_REPO" || true)"

  local base_app_digest="${app_info%%|*}"
  local base_app_rev="${app_info#*|}"
  local base_litellm_digest="${litellm_info%%|*}"
  local base_litellm_rev="${litellm_info#*|}"

  if [[ ! "$base_app_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    log_error "Could not determine immutable running RepoDigest for agent-orchestrator; refusing unsafe :latest rollback baseline."
    exit 5
  fi
  if [[ ! "$base_litellm_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    log_error "Could not determine immutable running RepoDigest for litellm; refusing unsafe :latest rollback baseline."
    exit 5
  fi

  local base_sha="$base_app_rev"
  if [[ -z "$base_sha" ]]; then
    base_sha="$base_litellm_rev"
  fi
  if [[ -z "$base_sha" ]]; then
    local env_tag
    env_tag="$(read_env_value "IMAGE_TAG" "")"
    if [[ "$env_tag" =~ ^[0-9a-f]{40}$ ]]; then
      base_sha="$env_tag"
    else
      base_sha="0000000000000000000000000000000000000000"
    fi
  fi

  local snapshot_id="baseline-${base_app_digest:7:12}"
  local snap_dir="${SNAPSHOTS_DIR}/${snapshot_id}"
  mkdir -p "$snap_dir"

  local source_compose=""
  if [[ -f "$TRUSTED_COMPOSE_FILE" ]]; then
    source_compose="$TRUSTED_COMPOSE_FILE"
  elif [[ -f "$HOST_COMPOSE_FILE" ]]; then
    source_compose="$HOST_COMPOSE_FILE"
  else
    log_error "Neither $TRUSTED_COMPOSE_FILE nor $HOST_COMPOSE_FILE exists to capture baseline Compose configuration."
    exit 5
  fi

  cp "$source_compose" "${snap_dir}/docker-compose.deploy.yml"
  chmod 644 "${snap_dir}/docker-compose.deploy.yml"
  if [[ ! -f "$TRUSTED_COMPOSE_FILE" ]]; then
    cp "$source_compose" "$TRUSTED_COMPOSE_FILE"
    chmod 644 "$TRUSTED_COMPOSE_FILE"
  fi

  local compose_hash
  compose_hash="$(sha256sum "${snap_dir}/docker-compose.deploy.yml" | awk '{print $1}')"

  write_release_json \
    "$CURRENT_FILE" \
    "$base_sha" \
    "$base_app_digest" \
    "$base_litellm_digest" \
    "0" \
    "baseline" \
    "$snapshot_id" \
    "$compose_hash" \
    "$(log_ts)"

  log_info "Recorded immutable baseline: sha=${base_sha} app=${base_app_digest} litellm=${base_litellm_digest}"
}

handle_interrupted_state() {
  if [[ ! -f "$IN_PROGRESS_FILE" ]]; then
    return 0
  fi
  local interrupted_sha
  interrupted_sha="$(json_get "$IN_PROGRESS_FILE" "target.release_sha" "unknown")"
  log_warn "Detected incomplete/interrupted deployment marker for release ${interrupted_sha}."

  if [[ ! -f "$CURRENT_FILE" ]]; then
    local base_sha base_app base_litellm base_seq base_mode base_snap base_hash base_ts
    base_sha="$(json_get "$IN_PROGRESS_FILE" "baseline.release_sha" "")"
    base_app="$(json_get "$IN_PROGRESS_FILE" "baseline.app_digest" "")"
    base_litellm="$(json_get "$IN_PROGRESS_FILE" "baseline.litellm_digest" "")"
    base_seq="$(json_get "$IN_PROGRESS_FILE" "baseline.release_seq" "0")"
    base_mode="$(json_get "$IN_PROGRESS_FILE" "baseline.deploy_mode" "baseline")"
    base_snap="$(json_get "$IN_PROGRESS_FILE" "baseline.snapshot_id" "")"
    base_hash="$(json_get "$IN_PROGRESS_FILE" "baseline.compose_sha256" "")"
    base_ts="$(json_get "$IN_PROGRESS_FILE" "baseline.deployed_at" "$(log_ts)")"
    if [[ -n "$base_sha" && -n "$base_app" && -n "$base_litellm" ]]; then
      write_release_json "$CURRENT_FILE" "$base_sha" "$base_app" "$base_litellm" "$base_seq" "$base_mode" "$base_snap" "$base_hash" "$base_ts"
      log_warn "Restored current.json baseline from interrupted deployment record."
    fi
  fi

  append_history "INTERRUPTED_RECOVERY" "$interrupted_sha" "$APP_DIGEST" "$LITELLM_DIGEST" "Recovered baseline before starting new deployment"
}

# ------------------------------------------------------------------------------
# Health Verification & Zero-LLM Smoke Tests
# ------------------------------------------------------------------------------
check_all_containers_healthy() {
  local missing=()
  local unhealthy=()
  for svc in "${EXPECTED_SERVICES[@]}"; do
    local state
    state="$(docker inspect --format '{{.State.Running}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$svc" 2>/dev/null || echo "MISSING")"
    if [[ "$state" == "MISSING" ]]; then
      missing+=("$svc")
    elif [[ "$state" != "true|healthy" ]]; then
      unhealthy+=("${svc}=${state}")
    fi
  done
  if [[ ${#missing[@]} -gt 0 || ${#unhealthy[@]} -gt 0 ]]; then
    log_info "Waiting for containers: missing=[${missing[*]:-}] unhealthy=[${unhealthy[*]:-}]"
    return 1
  fi
  return 0
}

wait_for_stack_health() {
  local deadline=$(( $(date +%s) + HEALTH_TIMEOUT_SECONDS ))
  while true; do
    if check_all_containers_healthy; then
      log_info "All ${#EXPECTED_SERVICES[@]} containers are running and healthy."
      return 0
    fi
    if [[ $(date +%s) -ge $deadline ]]; then
      log_error "Timed out after ${HEALTH_TIMEOUT_SECONDS}s waiting for all ${#EXPECTED_SERVICES[@]} containers to become healthy."
      return 1
    fi
    sleep "$HEALTH_POLL_INTERVAL_SECONDS"
  done
}

run_smoke_tests() {
  local orch_port st_port
  orch_port="$(read_env_value "ORCHESTRATOR_PORT" "8000")"
  st_port="$(read_env_value "STREAMLIT_PORT" "8501")"

  if [[ ! "$orch_port" =~ ^[0-9]+$ ]]; then orch_port="8000"; fi
  if [[ ! "$st_port" =~ ^[0-9]+$ ]]; then st_port="8501"; fi

  local health_json ready_json
  if ! health_json="$(curl -fsS --max-time "$SMOKE_TIMEOUT_SECONDS" "http://127.0.0.1:${orch_port}/health")"; then
    log_error "Smoke test failed: orchestrator /health unreachable on port ${orch_port}"
    return 1
  fi

  if ! python3 - "$health_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert data.get("status") == "healthy", f"unexpected status: {data.get('status')}"
assert data.get("postgres_connected") is True, "postgres_connected is not true"
PY
  then
    log_error "Smoke test failed: orchestrator /health payload invalid"
    return 1
  fi

  if ! ready_json="$(curl -fsS --max-time "$SMOKE_TIMEOUT_SECONDS" "http://127.0.0.1:${orch_port}/ready")"; then
    log_error "Smoke test failed: orchestrator /ready returned non-200 on port ${orch_port}"
    return 1
  fi

  if ! python3 - "$ready_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert data.get("status") == "ready", f"unexpected readiness status: {data.get('status')}"
PY
  then
    log_error "Smoke test failed: orchestrator /ready payload invalid"
    return 1
  fi

  if ! curl -fsS --max-time "$SMOKE_TIMEOUT_SECONDS" "http://127.0.0.1:${st_port}/_stcore/health" >/dev/null; then
    log_error "Smoke test failed: Streamlit /_stcore/health unreachable on port ${st_port}"
    return 1
  fi

  log_info "Smoke tests passed (orchestrator /health, /ready, and Streamlit /_stcore/health; 0 LLM calls)."
  return 0
}

# ------------------------------------------------------------------------------
# Disk Space & Compose Config Validation
# ------------------------------------------------------------------------------
check_disk_space() {
  local check_path="$STATE_DIR"
  local avail_mb
  avail_mb="$(df -Pm "$check_path" | awk 'NR==2 {print $4}')"
  if [[ -z "$avail_mb" || ! "$avail_mb" =~ ^[0-9]+$ ]]; then
    log_error "Unable to determine available disk space on $check_path"
    exit 6
  fi
  if (( avail_mb < MIN_FREE_DISK_MB )); then
    log_error "Insufficient disk space on ${check_path}: ${avail_mb} MB free < required ${MIN_FREE_DISK_MB} MB"
    exit 6
  fi
  log_info "Disk space check passed: ${avail_mb} MB available (minimum ${MIN_FREE_DISK_MB} MB)."
}

extract_and_validate_compose() {
  local image_ref="$1"
  local dest_compose="$2"

  WORK_TMP_DIR="$(mktemp -d "${STATE_DIR}/tmp.XXXXXX")"
  chmod 700 "$WORK_TMP_DIR"

  local cid=""
  cid="$(docker create "$image_ref")"
  if [[ -z "$cid" ]]; then
    log_error "Failed to create temporary extraction container from ${image_ref}"
    return 1
  fi

  if ! docker cp "${cid}:/app/docker-compose.deploy.yml" "$dest_compose"; then
    docker rm -f "$cid" >/dev/null 2>&1 || true
    log_error "Failed to extract /app/docker-compose.deploy.yml from ${image_ref}"
    return 1
  fi
  docker rm -f "$cid" >/dev/null 2>&1 || true

  if [[ ! -s "$dest_compose" ]]; then
    log_error "Extracted docker-compose.deploy.yml is empty"
    return 1
  fi

  # Verify structural invariants: expected services & persistent volume names
  python3 - "$dest_compose" "${EXPECTED_SERVICES[*]}" "${EXPECTED_VOLUMES[*]}" <<'PY'
import re, sys

compose_path = sys.argv[1]
expected_services = sys.argv[2].split()
expected_volumes = sys.argv[3].split()

content = open(compose_path, "r", encoding="utf-8").read()
for svc in expected_services:
    if not re.search(rf"(?m)^  {re.escape(svc)}:\s*$", content):
        raise SystemExit(f"Missing expected service in extracted Compose file: {svc}")
for vol in expected_volumes:
    if not re.search(rf"(?m)^  {re.escape(vol)}:\s*$", content):
        raise SystemExit(f"Missing expected persistent volume in extracted Compose file: {vol}")
if "APP_IMAGE_REF" not in content or "LITELLM_IMAGE_REF" not in content:
    raise SystemExit("Extracted Compose file does not support digest-pinned APP_IMAGE_REF/LITELLM_IMAGE_REF")
PY

  # Validate rendered Compose config without printing secrets
  local tmp_env="${WORK_TMP_DIR}/validate.env"
  cp "$ENV_FILE" "$tmp_env"
  chmod 600 "$tmp_env"
  update_env_image_refs "$tmp_env" "$RELEASE_SHA" "$APP_IMAGE_REF" "$LITELLM_IMAGE_REF"

  if ! docker compose \
    -p "$COMPOSE_PROJECT_NAME" \
    -f "$dest_compose" \
    --env-file "$tmp_env" \
    --project-directory "$DEPLOY_DIR" \
    config -q >/dev/null 2>"${WORK_TMP_DIR}/compose_validate.err"; then
    log_error "Extracted docker-compose.deploy.yml failed Compose validation:"
    sed -E 's/(KEY|PASSWORD|SECRET|TOKEN)=.*/\1=<REDACTED>/g' "${WORK_TMP_DIR}/compose_validate.err" >&2 || true
    return 1
  fi

  log_info "Extracted and validated docker-compose.deploy.yml from ${image_ref}."
  return 0
}

# ------------------------------------------------------------------------------
# Automatic Rollback Execution
# ------------------------------------------------------------------------------
perform_rollback() {
  local base_sha="$1"
  local base_app_ref="$2"
  local base_litellm_ref="$3"
  local base_snap_id="$4"

  log_warn "Initiating automatic rollback to known-good baseline: sha=${base_sha} snapshot=${base_snap_id}"
  log_warn "Note: Container rollback does not automatically reverse incompatible PostgreSQL schema migrations."

  local base_compose="${SNAPSHOTS_DIR}/${base_snap_id}/docker-compose.deploy.yml"
  if [[ ! -f "$base_compose" ]]; then
    log_error "Baseline Compose snapshot missing at ${base_compose}; rollback cannot guarantee compatible configuration."
    return 1
  fi

  if [[ -f "$ENV_BACKUP_FILE" ]]; then
    # Restore non-secret image refs while preserving any valid secrets in .env
    update_env_image_refs "$ENV_FILE" "$base_sha" "$base_app_ref" "$base_litellm_ref"
  else
    update_env_image_refs "$ENV_FILE" "$base_sha" "$base_app_ref" "$base_litellm_ref"
  fi

  cp "$base_compose" "${TRUSTED_COMPOSE_FILE}.tmp.$$"
  chmod 644 "${TRUSTED_COMPOSE_FILE}.tmp.$$"
  mv -f "${TRUSTED_COMPOSE_FILE}.tmp.$$" "$TRUSTED_COMPOSE_FILE"

  cp "$base_compose" "${HOST_COMPOSE_FILE}.tmp.$$"
  chmod 644 "${HOST_COMPOSE_FILE}.tmp.$$"
  mv -f "${HOST_COMPOSE_FILE}.tmp.$$" "$HOST_COMPOSE_FILE"

  if ! timeout "$COMPOSE_UP_TIMEOUT_SECONDS" docker compose \
    -p "$COMPOSE_PROJECT_NAME" \
    -f "$TRUSTED_COMPOSE_FILE" \
    --env-file "$ENV_FILE" \
    --project-directory "$DEPLOY_DIR" \
    up -d --no-build --remove-orphans; then
    log_error "docker compose up failed during rollback!"
    return 1
  fi

  if ! wait_for_stack_health; then
    log_error "Health check failed after rollback!"
    return 1
  fi

  if ! run_smoke_tests; then
    log_error "Smoke tests failed after rollback!"
    return 1
  fi

  return 0
}

# ------------------------------------------------------------------------------
# Safe Image Cleanup (Preserve Current + Previous Known-Good, Never Prune Volumes)
# ------------------------------------------------------------------------------
cleanup_old_images() {
  local keep_refs=()
  local cur_app cur_lit prev_app prev_lit
  cur_app="$(json_get "$CURRENT_FILE" "app_image_ref" "")"
  cur_lit="$(json_get "$CURRENT_FILE" "litellm_image_ref" "")"
  prev_app="$(json_get "$PREVIOUS_FILE" "app_image_ref" "")"
  prev_lit="$(json_get "$PREVIOUS_FILE" "litellm_image_ref" "")"

  for r in "$cur_app" "$cur_lit" "$prev_app" "$prev_lit"; do
    [[ -n "$r" ]] && keep_refs+=("$r")
  done

  local keep_ids_file
  keep_ids_file="$(mktemp "${STATE_DIR}/keep_ids.XXXXXX")"
  for r in "${keep_refs[@]}"; do
    docker image inspect --format '{{.Id}}' "$r" >>"$keep_ids_file" 2>/dev/null || true
  done
  docker ps -aq | while read -r cid; do
    [[ -n "$cid" ]] && docker inspect --format '{{.Image}}' "$cid" >>"$keep_ids_file" 2>/dev/null || true
  done

  local candidate_ids
  candidate_ids="$(
    {
      docker images --no-trunc --format '{{.Repository}}:{{.Tag}}|{{.ID}}' "$APP_IMAGE_REPO" 2>/dev/null || true
      docker images --no-trunc --format '{{.Repository}}:{{.Tag}}|{{.ID}}' "$LITELLM_IMAGE_REPO" 2>/dev/null || true
    } | sort -u
  )"

  while IFS= read -r entry; do
    [[ -z "$entry" ]] && continue
    local ref="${entry%%|*}"
    local img_id="${entry#*|}"
    if grep -Fxq "$img_id" "$keep_ids_file"; then
      continue
    fi
    if [[ "$ref" == *":<none>" ]]; then
      docker image rm "$img_id" >/dev/null 2>&1 || true
    else
      docker image rm "$ref" >/dev/null 2>&1 || true
    fi
  done <<<"$candidate_ids"

  rm -f "$keep_ids_file"
}

# ==============================================================================
# Main Execution Flow
# ==============================================================================
main() {
  ensure_safe_paths

  # Acquire exclusive server-side lock via flock
  exec 9>"$LOCK_FILE"
  if [[ "$LOCK_WAIT_SECONDS" == "0" ]]; then
    if ! flock -n 9; then
      log_error "Another deployment is already in progress (lock held: $LOCK_FILE)."
      printf 'DEPLOY_RESULT=LOCK_CONTENTION\n'
      exit 4
    fi
  else
    if ! flock -w "$LOCK_WAIT_SECONDS" 9; then
      log_error "Timed out waiting ${LOCK_WAIT_SECONDS}s for deployment lock ($LOCK_FILE)."
      printf 'DEPLOY_RESULT=LOCK_CONTENTION\n'
      exit 4
    fi
  fi

  log_info "Starting deployment: sha=${RELEASE_SHA} seq=${RELEASE_SEQ} mode=${DEPLOY_MODE}"
  log_info "Target app image: ${APP_IMAGE_REF}"
  log_info "Target litellm image: ${LITELLM_IMAGE_REF}"

  handle_interrupted_state

  if [[ ! -f "$CURRENT_FILE" ]]; then
    capture_initial_baseline
  fi

  local cur_sha cur_app_digest cur_litellm_digest cur_seq cur_mode cur_snap cur_hash cur_ts
  cur_sha="$(json_get "$CURRENT_FILE" "release_sha" "")"
  cur_app_digest="$(json_get "$CURRENT_FILE" "app_digest" "")"
  cur_litellm_digest="$(json_get "$CURRENT_FILE" "litellm_digest" "")"
  cur_seq="$(json_get "$CURRENT_FILE" "release_seq" "0")"
  cur_mode="$(json_get "$CURRENT_FILE" "deploy_mode" "baseline")"
  cur_snap="$(json_get "$CURRENT_FILE" "snapshot_id" "")"
  cur_hash="$(json_get "$CURRENT_FILE" "compose_sha256" "")"
  cur_ts="$(json_get "$CURRENT_FILE" "deployed_at" "")"

  # Reject stale automatic deployments
  if [[ "$DEPLOY_MODE" == "auto" && "$cur_seq" =~ ^[0-9]+$ && "$RELEASE_SEQ" =~ ^[0-9]+$ ]]; then
    if (( cur_seq > 0 && RELEASE_SEQ > 0 && RELEASE_SEQ < cur_seq )); then
      log_error "Stale automatic release rejected: target seq ${RELEASE_SEQ} < deployed seq ${cur_seq} (current=${cur_sha})."
      append_history "STALE_REJECTED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "target_seq=${RELEASE_SEQ} < current_seq=${cur_seq}"
      printf 'DEPLOY_RESULT=STALE_REJECTED\n'
      exit 3
    fi
    if (( cur_seq > 0 && RELEASE_SEQ == cur_seq )) && [[ "$RELEASE_SHA" != "$cur_sha" ]]; then
      log_error "Stale/conflicting automatic release rejected: seq ${RELEASE_SEQ} already deployed under ${cur_sha}."
      append_history "STALE_REJECTED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "conflicting_seq=${RELEASE_SEQ}"
      printf 'DEPLOY_RESULT=STALE_REJECTED\n'
      exit 3
    fi
  fi

  # Idempotency check when no interrupted deployment is pending
  if [[ ! -f "$IN_PROGRESS_FILE" ]] && \
     [[ "$cur_sha" == "$RELEASE_SHA" && "$cur_app_digest" == "$APP_DIGEST" && "$cur_litellm_digest" == "$LITELLM_DIGEST" ]]; then
    if check_all_containers_healthy && run_smoke_tests; then
      update_env_image_refs "$ENV_FILE" "$RELEASE_SHA" "$APP_IMAGE_REF" "$LITELLM_IMAGE_REF"
      log_info "Release ${RELEASE_SHA} is already deployed and healthy (idempotent no-op)."
      printf 'DEPLOY_RESULT=NOOP_ALREADY_DEPLOYED\n'
      exit 0
    fi
    log_warn "Target release ${RELEASE_SHA} matches current metadata but stack is not healthy; reconciling."
  fi

  # Check disk space and pull images BEFORE modifying any running containers
  check_disk_space

  log_info "Pulling target images by immutable digest..."
  if ! timeout "$PULL_TIMEOUT_SECONDS" docker pull "$APP_IMAGE_REF"; then
    log_error "Failed to pull ${APP_IMAGE_REF}; running containers remain untouched."
    append_history "PULL_FAILED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Failed pulling app image"
    printf 'DEPLOY_RESULT=PULL_FAILED\n'
    exit 7
  fi
  if ! timeout "$PULL_TIMEOUT_SECONDS" docker pull "$LITELLM_IMAGE_REF"; then
    log_error "Failed to pull ${LITELLM_IMAGE_REF}; running containers remain untouched."
    append_history "PULL_FAILED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Failed pulling litellm image"
    printf 'DEPLOY_RESULT=PULL_FAILED\n'
    exit 7
  fi

  # Verify OCI revision label if present on pulled app image
  local pulled_rev
  pulled_rev="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$APP_IMAGE_REF" 2>/dev/null || true)"
  if [[ -n "$pulled_rev" && "$pulled_rev" =~ ^[0-9a-f]{40}$ && "$pulled_rev" != "$RELEASE_SHA" ]]; then
    log_error "OCI revision mismatch on ${APP_IMAGE_REF}: image=${pulled_rev} expected=${RELEASE_SHA}"
    printf 'DEPLOY_RESULT=PROVENANCE_MISMATCH\n'
    exit 8
  fi

  # Extract and validate versioned Compose config from pulled app image
  local staged_compose="${STATE_DIR}/staged.docker-compose.deploy.yml"
  if ! extract_and_validate_compose "$APP_IMAGE_REF" "$staged_compose"; then
    rm -f "$staged_compose"
    append_history "CONFIG_INVALID" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Compose extraction/validation failed"
    printf 'DEPLOY_RESULT=CONFIG_INVALID\n'
    exit 9
  fi

  local target_snap_id="${RELEASE_SHA:0:12}-${APP_DIGEST:7:8}"
  local target_snap_dir="${SNAPSHOTS_DIR}/${target_snap_id}"
  mkdir -p "$target_snap_dir"
  cp "$staged_compose" "${target_snap_dir}/docker-compose.deploy.yml"
  chmod 644 "${target_snap_dir}/docker-compose.deploy.yml"
  rm -f "$staged_compose"

  local target_compose_hash
  target_compose_hash="$(sha256sum "${target_snap_dir}/docker-compose.deploy.yml" | awk '{print $1}')"

  # Write durable in_progress marker BEFORE mutating .env or containers
  python3 - "$IN_PROGRESS_FILE" "$CURRENT_FILE" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "$RELEASE_SEQ" "$DEPLOY_MODE" "$(log_ts)" <<'PY'
import json, os, sys

in_prog, cur_file, sha, app_d, litellm_d, seq, mode, ts = sys.argv[1:9]
with open(cur_file, "r", encoding="utf-8") as fh:
    baseline = json.load(fh)
payload = {
    "started_at": ts,
    "baseline": baseline,
    "target": {
        "release_sha": sha,
        "app_digest": app_d,
        "litellm_digest": litellm_d,
        "release_seq": int(seq),
        "deploy_mode": mode,
    },
}
tmp = f"{in_prog}.tmp.{os.getpid()}"
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, sort_keys=True)
    fh.write("\n")
    fh.flush()
    os.fsync(fh.fileno())
os.replace(tmp, in_prog)
PY

  # Preserve secret backup and update ONLY non-secret image ref keys in .env
  cp -p "$ENV_FILE" "$ENV_BACKUP_FILE"
  chmod 600 "$ENV_BACKUP_FILE"
  update_env_image_refs "$ENV_FILE" "$RELEASE_SHA" "$APP_IMAGE_REF" "$LITELLM_IMAGE_REF"

  cp "${target_snap_dir}/docker-compose.deploy.yml" "${TRUSTED_COMPOSE_FILE}.tmp.$$"
  chmod 644 "${TRUSTED_COMPOSE_FILE}.tmp.$$"
  mv -f "${TRUSTED_COMPOSE_FILE}.tmp.$$" "$TRUSTED_COMPOSE_FILE"

  cp "${target_snap_dir}/docker-compose.deploy.yml" "${HOST_COMPOSE_FILE}.tmp.$$"
  chmod 644 "${HOST_COMPOSE_FILE}.tmp.$$"
  mv -f "${HOST_COMPOSE_FILE}.tmp.$$" "$HOST_COMPOSE_FILE"

  local deploy_ok=true
  log_info "Applying Compose deployment (project=${COMPOSE_PROJECT_NAME})..."
  if ! timeout "$COMPOSE_UP_TIMEOUT_SECONDS" docker compose \
    -p "$COMPOSE_PROJECT_NAME" \
    -f "$TRUSTED_COMPOSE_FILE" \
    --env-file "$ENV_FILE" \
    --project-directory "$DEPLOY_DIR" \
    up -d --no-build --remove-orphans; then
    log_error "docker compose up failed for release ${RELEASE_SHA}."
    deploy_ok=false
  fi

  if [[ "$deploy_ok" == "true" ]]; then
    if ! wait_for_stack_health; then
      deploy_ok=false
    fi
  fi

  if [[ "$deploy_ok" == "true" ]]; then
    if ! run_smoke_tests; then
      deploy_ok=false
    fi
  fi

  if [[ "$deploy_ok" != "true" ]]; then
    local base_app_ref="${APP_IMAGE_REPO}@${cur_app_digest}"
    local base_litellm_ref="${LITELLM_IMAGE_REPO}@${cur_litellm_digest}"
    if perform_rollback "$cur_sha" "$base_app_ref" "$base_litellm_ref" "$cur_snap"; then
      rm -f "$IN_PROGRESS_FILE" "$ENV_BACKUP_FILE"
      append_history "ROLLED_BACK" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Rolled back cleanly to ${cur_sha}"
      log_error "Deployment of ${RELEASE_SHA} FAILED; automatic rollback to ${cur_sha} SUCCEEDED."
      printf 'DEPLOY_RESULT=ROLLED_BACK\n'
      exit 10
    else
      append_history "ROLLBACK_FAILED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Failed rolling back to ${cur_sha}"
      log_error "CRITICAL: Deployment of ${RELEASE_SHA} FAILED AND automatic rollback to ${cur_sha} FAILED!"
      docker compose -p "$COMPOSE_PROJECT_NAME" -f "$TRUSTED_COMPOSE_FILE" --env-file "$ENV_FILE" --project-directory "$DEPLOY_DIR" ps || true
      printf 'DEPLOY_RESULT=ROLLBACK_FAILED\n'
      exit 20
    fi
  fi

  # Deployment succeeded: promote current -> previous, write new current, cleanup
  cp "$CURRENT_FILE" "${PREVIOUS_FILE}.tmp.$$"
  mv -f "${PREVIOUS_FILE}.tmp.$$" "$PREVIOUS_FILE"

  write_release_json \
    "$CURRENT_FILE" \
    "$RELEASE_SHA" \
    "$APP_DIGEST" \
    "$LITELLM_DIGEST" \
    "$RELEASE_SEQ" \
    "$DEPLOY_MODE" \
    "$target_snap_id" \
    "$target_compose_hash" \
    "$(log_ts)"

  rm -f "$IN_PROGRESS_FILE" "$ENV_BACKUP_FILE"
  append_history "SUCCEEDED" "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "Deployed successfully"

  cleanup_old_images

  log_info "Deployment of ${RELEASE_SHA} completed successfully."
  printf 'DEPLOY_RESULT=SUCCEEDED\n'
  exit 0
}

main "$@"
