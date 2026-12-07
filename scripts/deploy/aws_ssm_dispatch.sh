#!/usr/bin/env bash
# ==============================================================================
# AI Invoice Auditor — GitHub Actions to AWS SSM Deployment Dispatcher
# ==============================================================================
# Checks EC2 instance state, waits boundedly for SSM Agent readiness, invokes
# the restricted `AIInvoiceAuditor-DeployRelease` SSM document, polls execution
# with eventual-consistency handling, and reports deployment/rollback outcomes.
# ==============================================================================

set -euo pipefail

: "${EC2_INSTANCE_ID:?EC2_INSTANCE_ID must be set}"
: "${RELEASE_SHA:?RELEASE_SHA must be set}"
: "${APP_DIGEST:?APP_DIGEST must be set}"
: "${LITELLM_DIGEST:?LITELLM_DIGEST must be set}"

RELEASE_SEQ="${RELEASE_SEQ:-0}"
DEPLOY_MODE="${DEPLOY_MODE:-auto}"
SSM_DOCUMENT_NAME="${SSM_DOCUMENT_NAME:-AIInvoiceAuditor-DeployRelease}"
SSM_TIMEOUT_SECONDS="${SSM_TIMEOUT_SECONDS:-600}"
EC2_PENDING_POLL_ATTEMPTS="${EC2_PENDING_POLL_ATTEMPTS:-6}"
EC2_PENDING_POLL_INTERVAL="${EC2_PENDING_POLL_INTERVAL:-10}"
SSM_READY_POLL_ATTEMPTS="${SSM_READY_POLL_ATTEMPTS:-12}"
SSM_READY_POLL_INTERVAL="${SSM_READY_POLL_INTERVAL:-10}"
SSM_EXEC_POLL_TIMEOUT="${SSM_EXEC_POLL_TIMEOUT:-660}"
SSM_EXEC_POLL_INTERVAL="${SSM_EXEC_POLL_INTERVAL:-5}"
SSM_EVENTUAL_GRACE_SECONDS="${SSM_EVENTUAL_GRACE_SECONDS:-60}"

if [[ ! "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "ERROR: Invalid RELEASE_SHA: '${RELEASE_SHA}'" >&2
  exit 2
fi
if [[ ! "$APP_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "ERROR: Invalid APP_DIGEST: '${APP_DIGEST}'" >&2
  exit 2
fi
if [[ ! "$LITELLM_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "ERROR: Invalid LITELLM_DIGEST: '${LITELLM_DIGEST}'" >&2
  exit 2
fi

write_summary() {
  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    cat >>"$GITHUB_STEP_SUMMARY"
  fi
}

write_output() {
  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf '%s\n' "$1" >>"$GITHUB_OUTPUT"
  fi
}

redact_output() {
  sed -E 's/(sk-[A-Za-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{10,}|AKIA[0-9A-Z]{16}|(POSTGRES_PASSWORD|LITELLM_MASTER_KEY|API_AUTH_KEY|GEMINI_API_KEY|GROQ_API_KEY|OPENROUTER_API_KEY)=[^[:space:]]+)/<REDACTED>/g'
}

get_ec2_state() {
  aws ec2 describe-instances \
    --instance-ids "$EC2_INSTANCE_ID" \
    --query 'Reservations[0].Instances[0].State.Name' \
    --output text
}

EC2_STATE="$(get_ec2_state)"
echo "EC2 instance ${EC2_INSTANCE_ID} state: ${EC2_STATE}"

if [[ "$EC2_STATE" == "stopped" || "$EC2_STATE" == "stopping" || "$EC2_STATE" == "shutting-down" || "$EC2_STATE" == "terminated" ]]; then
  echo "Deployment safely skipped because EC2 instance is '${EC2_STATE}'. Release ${RELEASE_SHA} was NOT deployed."
  write_output "deployed=false"
  write_output "status=skipped_ec2_${EC2_STATE}"
  write_summary <<EOF
### Deployment Skipped (EC2 ${EC2_STATE})
- **Status:** Not deployed (EC2 instance is \`${EC2_STATE}\`; instance was **not** started automatically).
- **Verified Release SHA:** \`${RELEASE_SHA}\`
- **App Image Digest:** \`${APP_DIGEST}\`
- **LiteLLM Image Digest:** \`${LITELLM_DIGEST}\`

#### Deploy Manually After Starting EC2
1. Start the EC2 instance in AWS Console.
2. Open **GitHub → Actions → Continuous Deployment to EC2 → Run workflow** (branch \`main\`).
3. Enter \`release_sha\`: \`${RELEASE_SHA}\`
EOF
  exit 0
fi

if [[ "$EC2_STATE" == "pending" ]]; then
  echo "EC2 instance is pending; waiting for running state..."
  for _ in $(seq 1 "$EC2_PENDING_POLL_ATTEMPTS"); do
    sleep "$EC2_PENDING_POLL_INTERVAL"
    EC2_STATE="$(get_ec2_state)"
    if [[ "$EC2_STATE" == "running" ]]; then
      break
    fi
  done
fi

if [[ "$EC2_STATE" != "running" ]]; then
  echo "ERROR: EC2 instance is in unexpected state '${EC2_STATE}'." >&2
  write_output "deployed=false"
  write_output "status=unexpected_ec2_${EC2_STATE}"
  exit 1
fi

SSM_PING="Unknown"
SSM_ONLINE="false"
for attempt in $(seq 1 "$SSM_READY_POLL_ATTEMPTS"); do
  SSM_PING="$(aws ssm describe-instance-information \
    --filters "Key=InstanceIds,Values=${EC2_INSTANCE_ID}" \
    --query 'InstanceInformationList[0].PingStatus' \
    --output text 2>/dev/null || echo "None")"
  echo "SSM readiness check (${attempt}/${SSM_READY_POLL_ATTEMPTS}): PingStatus=${SSM_PING}"
  if [[ "$SSM_PING" == "Online" ]]; then
    SSM_ONLINE="true"
    break
  fi
  if (( attempt < SSM_READY_POLL_ATTEMPTS )); then
    sleep "$SSM_READY_POLL_INTERVAL"
  fi
done

if [[ "$SSM_ONLINE" != "true" ]]; then
  echo "ERROR: EC2 instance is running but SSM Agent is unavailable (PingStatus=${SSM_PING})." >&2
  write_output "deployed=false"
  write_output "status=ssm_unavailable"
  write_summary <<EOF
### Deployment Failed (SSM Agent Unavailable)
- **EC2 State:** \`${EC2_STATE}\`
- **SSM PingStatus:** \`${SSM_PING}\` (after bounded wait)
- **Verified Release SHA:** \`${RELEASE_SHA}\`
EOF
  exit 1
fi

PARAMS_JSON="$(python3 - "$RELEASE_SHA" "$APP_DIGEST" "$LITELLM_DIGEST" "$RELEASE_SEQ" "$DEPLOY_MODE" <<'PY'
import json, sys
sha, app_d, lit_d, seq, mode = sys.argv[1:6]
print(json.dumps({
    "ReleaseSha": [sha],
    "AppImageDigest": [app_d],
    "LitellmImageDigest": [lit_d],
    "ReleaseSeq": [seq],
    "DeployMode": [mode],
}))
PY
)"

COMMAND_ID="$(aws ssm send-command \
  --instance-ids "$EC2_INSTANCE_ID" \
  --document-name "$SSM_DOCUMENT_NAME" \
  --timeout-seconds "$SSM_TIMEOUT_SECONDS" \
  --comment "Deploy ${RELEASE_SHA:0:12} (${DEPLOY_MODE})" \
  --parameters "$PARAMS_JSON" \
  --query 'Command.CommandId' \
  --output text)"

echo "Dispatched SSM CommandId: ${COMMAND_ID}"

STATUS="Pending"
INVOCATION_JSON=""
DEADLINE=$(( $(date +%s) + SSM_EXEC_POLL_TIMEOUT ))
GRACE_DEADLINE=$(( $(date +%s) + SSM_EVENTUAL_GRACE_SECONDS ))

while true; do
  set +e
  INVOCATION_JSON="$(aws ssm get-command-invocation \
    --command-id "$COMMAND_ID" \
    --instance-id "$EC2_INSTANCE_ID" \
    --output json 2>&1)"
  RC=$?
  set -e

  if [[ $RC -ne 0 ]]; then
    if printf '%s' "$INVOCATION_JSON" | grep -q "InvocationDoesNotExist" && [[ $(date +%s) -le $GRACE_DEADLINE ]]; then
      echo "Waiting for SSM invocation registration (eventual consistency)..."
      sleep "$SSM_EXEC_POLL_INTERVAL"
      continue
    fi
    echo "ERROR: aws ssm get-command-invocation failed: ${INVOCATION_JSON}" >&2
    exit 1
  fi

  STATUS="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("Status",""))' "$INVOCATION_JSON")"
  echo "SSM Command ${COMMAND_ID} status: ${STATUS}"

  case "$STATUS" in
    Pending|InProgress|Delayed)
      if [[ $(date +%s) -ge $DEADLINE ]]; then
        echo "ERROR: Bounded polling timeout reached while waiting for SSM command ${COMMAND_ID}." >&2
        exit 1
      fi
      sleep "$SSM_EXEC_POLL_INTERVAL"
      ;;
    Success|Failed|Cancelled|TimedOut|Undeliverable|Terminated)
      break
      ;;
    *)
      echo "ERROR: Unexpected SSM command status: ${STATUS}" >&2
      exit 1
      ;;
  esac
done

STDOUT_CONTENT="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("StandardOutputContent") or "")' "$INVOCATION_JSON" | redact_output)"
STDERR_CONTENT="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("StandardErrorContent") or "")' "$INVOCATION_JSON" | redact_output)"
DEPLOY_RESULT="$(printf '%s\n' "$STDOUT_CONTENT" | awk -F= '/^DEPLOY_RESULT=/{val=$2} END{print val}')"
[[ -z "$DEPLOY_RESULT" ]] && DEPLOY_RESULT="$STATUS"

echo "=== SSM Standard Output ==="
printf '%s\n' "$STDOUT_CONTENT"
if [[ -n "$STDERR_CONTENT" ]]; then
  echo "=== SSM Standard Error ==="
  printf '%s\n' "$STDERR_CONTENT" >&2
fi

write_output "ssm_status=${STATUS}"
write_output "deploy_result=${DEPLOY_RESULT}"
write_output "command_id=${COMMAND_ID}"

write_summary <<EOF
### EC2 Deployment Summary
- **SSM Status:** \`${STATUS}\`
- **Deploy Result:** \`${DEPLOY_RESULT}\`
- **Mode / Sequence:** \`${DEPLOY_MODE}\` (seq \`${RELEASE_SEQ}\`)
- **Release SHA:** \`${RELEASE_SHA}\`
- **App Image Digest:** \`${APP_DIGEST}\`
- **LiteLLM Image Digest:** \`${LITELLM_DIGEST}\`
- **SSM Command ID:** \`${COMMAND_ID}\`
EOF

if [[ "$DEPLOY_RESULT" == "ROLLED_BACK" ]]; then
  write_summary <<EOF
- **Rollback Status:** Automatic rollback **SUCCEEDED** (previous known-good release restored and verified healthy). Deployment still marked failed.
EOF
elif [[ "$DEPLOY_RESULT" == "ROLLBACK_FAILED" ]]; then
  write_summary <<EOF
- **Rollback Status:** CRITICAL — Automatic rollback **FAILED**. Manual intervention required on EC2.
EOF
fi

if [[ "$STATUS" != "Success" ]]; then
  echo "ERROR: Deployment failed (SSM Status=${STATUS}, DEPLOY_RESULT=${DEPLOY_RESULT})." >&2
  write_output "deployed=false"
  exit 1
fi

write_output "deployed=true"
