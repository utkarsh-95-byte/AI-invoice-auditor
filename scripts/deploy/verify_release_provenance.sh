#!/usr/bin/env bash
# ==============================================================================
# AI Invoice Auditor — Release Provenance & Digest Resolution
# ==============================================================================
# Verifies that a release commit belongs to `origin/main`, distinguishes
# automatic `workflow_call` (inherited caller event) from `workflow_dispatch`,
# and for manual deployments verifies that all required CI, security, and
# image-publishing jobs succeeded for the exact `head_sha` (independent of CD).
# ==============================================================================

set -euo pipefail

: "${EVENT_NAME:?EVENT_NAME must be set}"
: "${INPUT_SHA:?INPUT_SHA must be set}"
: "${REPO:?REPO must be set}"

INPUT_APP_DIGEST="${INPUT_APP_DIGEST:-}"
INPUT_LITELLM_DIGEST="${INPUT_LITELLM_DIGEST:-}"
APP_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app"
LITELLM_IMAGE_REPO="ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm"

if [[ ! "$INPUT_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "ERROR: release_sha must be a 40-character lowercase hex commit SHA (got: '${INPUT_SHA}')." >&2
  exit 1
fi

git fetch origin main >/dev/null 2>&1 || true
if ! git merge-base --is-ancestor "$INPUT_SHA" origin/main; then
  echo "ERROR: Commit ${INPUT_SHA} is not an ancestor of origin/main; untrusted commits cannot be deployed." >&2
  exit 1
fi

RELEASE_SEQ="$(git rev-list --count "$INPUT_SHA")"

# Reusable workflows inherit github.event_name from the caller (e.g. "push").
# Automatic workflow_call supplies both immutable digests; workflow_dispatch does not.
if [[ "$EVENT_NAME" != "workflow_dispatch" && -n "$INPUT_APP_DIGEST" && -n "$INPUT_LITELLM_DIGEST" ]]; then
  APP_DIGEST="$INPUT_APP_DIGEST"
  LITELLM_DIGEST="$INPUT_LITELLM_DIGEST"
  DEPLOY_MODE="auto"
else
  DEPLOY_MODE="manual"
  echo "Verifying CI, security scanning, and GHCR publishing provenance for ${INPUT_SHA}..."

  RUN_IDS="$(gh api "repos/${REPO}/actions/workflows/ci.yml/runs?head_sha=${INPUT_SHA}&branch=main&event=push&status=completed&per_page=20" \
    --jq ".workflow_runs[] | select(.head_sha == \"${INPUT_SHA}\") | .id")"

  if [[ -z "$RUN_IDS" ]]; then
    echo "ERROR: No completed main-branch CI Pipeline run found for commit ${INPUT_SHA}. Refusing unverified release." >&2
    exit 1
  fi

  VERIFIED_RUN_ID=""
  for run_id in $RUN_IDS; do
    JOBS_JSON="$(gh api "repos/${REPO}/actions/runs/${run_id}/jobs?per_page=100")"
    ALL_OK="$(python3 - "$JOBS_JSON" <<'PY'
import json, sys

jobs = json.loads(sys.argv[1]).get("jobs", [])

def check_exact(name: str) -> bool:
    matched = [j for j in jobs if j.get("name") == name]
    return len(matched) > 0 and all(j.get("conclusion") == "success" for j in matched)

def check_matrix(prefix: str, min_count: int = 2) -> bool:
    matched = [j for j in jobs if j.get("name", "") == prefix or j.get("name", "").startswith(f"{prefix} (")]
    return len(matched) >= min_count and all(j.get("conclusion") == "success" for j in matched)

required = [
    check_exact("Code Quality"),
    check_exact("Unit Tests"),
    check_exact("Integration Tests"),
    check_exact("Dependency Security"),
    check_exact("Secret Scanning"),
    check_matrix("Docker Build Validation", min_count=2),
    check_matrix("Container Vulnerability Scanning", min_count=2),
    check_exact("Publish Images to GHCR"),
]
print("true" if all(required) else "false")
PY
)"
    if [[ "$ALL_OK" == "true" ]]; then
      VERIFIED_RUN_ID="$run_id"
      break
    fi
  done

  if [[ -z "$VERIFIED_RUN_ID" ]]; then
    echo "ERROR: Commit ${INPUT_SHA} has no CI Pipeline run where all required CI, security, and GHCR publishing jobs succeeded. Refusing unverified release." >&2
    exit 1
  fi

  echo "Verified CI/security/publish provenance on run ${VERIFIED_RUN_ID} for ${INPUT_SHA}."

  resolve_ghcr_digest() {
    local repo="$1"
    local ref="${repo}:${INPUT_SHA}"
    local raw_json
    raw_json="$(docker buildx imagetools inspect "$ref" --raw)"
    local digest
    digest="$(printf '%s' "$raw_json" | sha256sum | awk '{print "sha256:" $1}')"
    if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
      echo "ERROR: Failed to resolve valid sha256 digest for ${ref}" >&2
      exit 1
    fi
    printf '%s\n' "$digest"
  }

  APP_DIGEST="$(resolve_ghcr_digest "$APP_IMAGE_REPO")"
  LITELLM_DIGEST="$(resolve_ghcr_digest "$LITELLM_IMAGE_REPO")"

  APP_CONFIG_REV="$(docker buildx imagetools inspect "${APP_IMAGE_REPO}@${APP_DIGEST}" --format '{{json .}}' \
    | jq -r '.image.config.Labels["org.opencontainers.image.revision"] // .manifest.annotations["org.opencontainers.image.revision"] // empty' || true)"
  if [[ -n "$APP_CONFIG_REV" && "$APP_CONFIG_REV" != "$INPUT_SHA" ]]; then
    echo "ERROR: GHCR image revision mismatch (found=${APP_CONFIG_REV}, expected=${INPUT_SHA})." >&2
    exit 1
  fi
fi

if [[ ! "$APP_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] || [[ ! "$LITELLM_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "ERROR: Invalid image digests resolved (app='${APP_DIGEST}', litellm='${LITELLM_DIGEST}')." >&2
  exit 1
fi

if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  {
    echo "release_sha=${INPUT_SHA}"
    echo "app_digest=${APP_DIGEST}"
    echo "litellm_digest=${LITELLM_DIGEST}"
    echo "release_seq=${RELEASE_SEQ}"
    echo "deploy_mode=${DEPLOY_MODE}"
  } >> "$GITHUB_OUTPUT"
fi
