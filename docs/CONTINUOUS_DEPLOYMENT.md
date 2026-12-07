# Continuous Deployment Architecture — AI Invoice Auditor (Phase 5)

This document describes the automated and manual Continuous Deployment (CD) architecture for deploying the 15-container AI Invoice Auditor stack to AWS EC2 (`ap-south-1`) using **GitHub Actions OIDC**, **immutable GHCR digest promotion**, and a **restricted AWS Systems Manager (SSM) Command document** — with **zero permanent AWS credentials**, **zero open SSH ports**, and **zero additional paid AWS services**.

---

## 1. Complete CI/CD Architecture

```
push to main
  ├──> CI Jobs (Ruff, Pytest unit, Integration PG/Redis/Qdrant, pip-audit, Gitleaks)
  └──> docker-build (Buildx linux/amd64 + deterministic OCI labels + tar.zst artifact)
         └──> container-security (loads exact tar.zst artifact; Trivy CRITICAL gate)
                └──> publish-images (loads exact scanned tar.zst; pushes <sha> + latest; outputs digests)
                       └──> deploy -> ./.github/workflows/cd-deploy.yml (workflow_call)
                                         ├── GitHub OIDC -> IAM Role (temporary STS credentials)
                                         ├── EC2 State Check (skip cleanly if stopped/stopping)
                                         ├── SSM Readiness Wait (bounded polling for PingStatus=Online)
                                         └── SSM SendCommand (AIInvoiceAuditor-DeployRelease)
                                               └── /opt/ai-invoice-auditor/bin/deploy.sh (root-owned, flock-locked)
                                                     ├── Capture baseline / recover interrupted state
                                                     ├── Reject stale automatic releases
                                                     ├── Pull @sha256: digests before touching stack
                                                     ├── Extract & validate docker-compose.deploy.yml
                                                     ├── Update non-secret image refs in .env
                                                     ├── docker compose up -d --no-build
                                                     ├── Verify 15 healthy containers + zero-LLM smoke tests
                                                     └── Automatic rollback on failure (exits non-zero)
```

### Artifact Integrity Promotion (No Rebuilds After Scanning)
`docker-build` builds `invoice-auditor-app:ci` and `invoice-auditor-litellm:ci` once, records each image's `IMAGE_ID` and archive SHA-256, and exports compressed tarballs (`verified-image-app`, `verified-image-litellm`). Both `container-security` (Trivy) and `publish-images` (GHCR push) load and verify those exact artifacts rather than running fresh `docker build` commands. The exact manifest digests pushed to GHCR (`app_digest`, `litellm_digest`) are passed to `cd-deploy.yml`.

---

## 2. OIDC and IAM Authentication

- **Identity Provider**: GitHub OIDC (`token.actions.githubusercontent.com`) configured in AWS IAM.
- **IAM Role**: `InvoiceAuditorGitHubDeployRole`, with trust policy restricted to `utkarsh-95-byte/AI-invoice-auditor` on `refs/heads/main`.
- **Workflow Permissions**:
  - [`.github/workflows/verify-aws-oidc.yml`](../.github/workflows/verify-aws-oidc.yml): `id-token: write`, `contents: read`.
  - [`.github/workflows/cd-deploy.yml`](../.github/workflows/cd-deploy.yml): `id-token: write`, `contents: read`, `actions: read`, `packages: read`.
- **Action Pinning**: `aws-actions/configure-aws-credentials` and all third-party actions are pinned to verified full 40-character commit SHAs.
- **Credential Hygiene**: Temporary STS credentials are never printed; `mask-aws-account-id: true` is enabled.

---

## 3. SSM Deployment Mechanism

Deployment uses `aws ssm send-command` via [`scripts/deploy/aws_ssm_dispatch.sh`](../scripts/deploy/aws_ssm_dispatch.sh) rather than SSH:

1. **EC2 Preflight**: Checks `aws ec2 describe-instances` state.
2. **SSM Readiness**: Polls `aws ssm describe-instance-information` (up to 12 attempts × 10s = 120s) for `PingStatus == "Online"`.
3. **Restricted Command Execution**: Invokes `AIInvoiceAuditor-DeployRelease` with only validated parameters (`ReleaseSha`, `AppImageDigest`, `LitellmImageDigest`, `ReleaseSeq`, `DeployMode`).
4. **Eventual-Consistency Polling**: Handles `InvocationDoesNotExist` during the initial 60s registration window and polls up to 660s for terminal status.
5. **Root-Owned Entrypoint**: SSM executes `/opt/ai-invoice-auditor/bin/deploy.sh` from `/opt/ai-invoice-auditor` (root-owned directories, non-modifiable by `ubuntu`).

---

## 4. Required GitHub Repository Variables

Configure under **GitHub Repository → Settings → Secrets and variables → Actions → Variables**:

| Variable | Example / Description |
|---|---|
| `AWS_REGION` | `ap-south-1` |
| `AWS_ROLE_ARN` | `arn:aws:iam::<AWS_ACCOUNT_ID>:role/InvoiceAuditorGitHubDeployRole` |
| `EC2_INSTANCE_ID` | `i-xxxxxxxxxxxxxxxxx` |
| `CD_ENABLED` | `true` (set only after EC2 bootstrap, SSM document creation, and IAM policy update are complete; prevents premature auto-deploys) |

No permanent AWS access keys (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) are used or stored.

---

## 5. One-Time Server Bootstrap

The EC2 instance runs [`scripts/deploy/bootstrap_ec2.sh`](../scripts/deploy/bootstrap_ec2.sh) once as `root`:

- Creates root-owned directories (`/opt/ai-invoice-auditor/bin`, `/opt/ai-invoice-auditor/etc`, `/etc/ai-invoice-auditor`, `/var/lib/ai-invoice-auditor/deploy/snapshots`) with `0755` permissions.
- Installs `deploy.sh` (`0755`, `root:root`) and static `deploy.conf` (`0644`, `root:root`).
- Copies the active Compose configuration to `/etc/ai-invoice-auditor/docker-compose.deploy.yml` (`0644`, `root:root`).
- Ensures `/root/.docker/config.json` has GHCR pull credentials if previously configured under `/home/ubuntu/.docker/config.json`.
- Inspects running containers (`agent-orchestrator`, `litellm`) to capture the initial `current.json` baseline using real immutable `@sha256:` `RepoDigests` (rather than `:latest`).
- Ensures `database/init/` permissions (`0755`/`0644`) and `.env` permissions (`0600`).

---

## 6. Custom SSM Document Creation

Document definition: [`scripts/deploy/aws/ssm-document-deploy-release.json`](../scripts/deploy/aws/ssm-document-deploy-release.json)

Key controls:
- `schemaVersion`: `"2.2"`
- `interpolationType`: `"ENV_VAR"` on all 5 parameters (`SSM_ReleaseSha`, `SSM_AppImageDigest`, `SSM_LitellmImageDigest`, `SSM_ReleaseSeq`, `SSM_DeployMode`) — zero `{{...}}` shell template substitution.
- Strict regex `allowedPattern` on every parameter (`^[0-9a-f]{40}$`, `^sha256:[0-9a-f]{64}$`, `^[0-9]{1,10}$`, `^(auto|manual)$`).
- Fixed `workingDirectory`: `"/opt/ai-invoice-auditor"` and fixed `timeoutSeconds`: `"600"`.

### AWS Console Steps to Create the Document
1. Open **AWS Console → Systems Manager → Documents** (region `ap-south-1`).
2. Click **Create document → Command or Session**.
3. Set **Name** to `AIInvoiceAuditor-DeployRelease`.
4. Select **Document type**: `Command document`, **Target type**: `/AWS::EC2::Instance` (optional/blank).
5. Switch **Content** to JSON, paste [`scripts/deploy/aws/ssm-document-deploy-release.json`](../scripts/deploy/aws/ssm-document-deploy-release.json), and click **Create document**.

---

## 7. Final IAM Policy (Least Privilege)

Policy definition: [`scripts/deploy/aws/iam-deploy-policy.json`](../scripts/deploy/aws/iam-deploy-policy.json)

- Grants `ec2:DescribeInstances` and `ssm:DescribeInstanceInformation` (read-only).
- Restricts `ssm:SendCommand` strictly to the single EC2 instance ARN and `arn:aws:ssm:ap-south-1:<AWS_ACCOUNT_ID>:document/AIInvoiceAuditor-DeployRelease`.
- Removes `AWS-RunShellScript` access completely.
- Never grants `ec2:StartInstances`, `ec2:StopInstances`, or `ec2:TerminateInstances`.

### AWS Console Steps to Update `InvoiceAuditorDeploymentPolicy`
1. Open **AWS Console → IAM → Roles → `InvoiceAuditorGitHubDeployRole`**.
2. Under **Permissions policies**, expand `InvoiceAuditorDeploymentPolicy` and click **Edit**.
3. Replace the JSON with [`scripts/deploy/aws/iam-deploy-policy.json`](../scripts/deploy/aws/iam-deploy-policy.json), substituting `<AWS_ACCOUNT_ID>` and `<EC2_INSTANCE_ID>`.
4. Click **Next → Save changes**.

---

## 8. Automatic and Manual Deployment

### Automatic Deployment (`push` to `main`)
Every merge/push to `main` runs the full CI + Trivy security pipeline, promotes the exact scanned images to GHCR, and calls `cd-deploy.yml` with `DeployMode=auto` and the monotonic `ReleaseSeq` (`git rev-list --count`).

### Manual Deployment (`workflow_dispatch`)
Use **GitHub → Actions → Continuous Deployment to EC2 → Run workflow** on branch `main` and provide `release_sha` (full 40-char commit SHA).

Provenance enforcement for manual deployments:
- Workflow must run on `refs/heads/main`.
- `release_sha` must match `^[0-9a-f]{40}$` and be an ancestor of `origin/main`.
- GitHub Actions API must show a completed `success` run of `CI Pipeline` on `main` for that `head_sha` where both `Container Vulnerability Scanning` and `Publish Images to GHCR` succeeded.
- Exact `@sha256:` digests are resolved directly from GHCR for `:${release_sha}` (never `:latest`), and the OCI `org.opencontainers.image.revision` label is verified.

### Concurrency & Stale Release Protection
- Both automatic and manual workflows share `concurrency: { group: production-ec2-deploy, cancel-in-progress: false }` so active deployments are never cancelled mid-flight.
- Server-side `flock` on `/var/lib/ai-invoice-auditor/deploy/deploy.lock` serializes/rejects overlapping local runs.
- `deploy.sh` rejects stale `auto` releases whose `release_seq` is older than the currently deployed `release_seq`, while permitting intentional `manual` deployments of verified prior releases.

---

## 9. Stopped-Instance Behaviour

Because the EC2 instance is normally stopped to conserve AWS credits:
- If `ec2:DescribeInstances` returns `stopped`, `stopping`, `shutting-down`, or `terminated`, `aws_ssm_dispatch.sh` **exits `0`**, skips `ssm:SendCommand`, never starts EC2, and posts a GitHub Step Summary showing the verified `release_sha` and digests alongside copy-paste instructions for manual deployment once the instance is started.
- If EC2 is `running` but SSM Agent does not report `Online` within 120 seconds, deployment **fails (`exit 1`)** with a clear diagnostic summary.

---

## 10. Version Tracking and Configuration Delivery

- **Durable Metadata** (`/var/lib/ai-invoice-auditor/deploy/`, survives EC2 reboots):
  - `current.json`: active verified release (`release_sha`, `app_digest`, `litellm_digest`, `release_seq`, `snapshot_id`, `compose_sha256`, `deployed_at`).
  - `previous.json`: prior known-good release.
  - `in_progress.json`: crash/interruption marker cleared only on completion or rollback.
  - `history.jsonl`: append-only audit log of deployments, skips, rejections, and rollbacks.
  - `snapshots/<snapshot_id>/docker-compose.deploy.yml`: versioned Compose file snapshot per release.
- **Versioned Compose Delivery**: `deploy.sh` extracts `/app/docker-compose.deploy.yml` from the pulled digest-pinned `app` image (`docker create` + `docker cp` + `docker rm`, without executing the container), validates structural invariants (all 15 services, 4 persistent volumes, digest env var support) and runs `docker compose ... config -q` without printing secrets.
- **`.env` Persistence**: `deploy.sh` atomically updates **only** `IMAGE_TAG`, `APP_IMAGE`, `LITELLM_IMAGE`, `APP_IMAGE_REF`, and `LITELLM_IMAGE_REF` in `/home/ubuntu/ai-invoice-auditor/.env`, preserving all secrets, comments, and `0600` permissions so manual `docker compose` runs never revert to `:latest`.

---

## 11. Rollback and Recovery

Automatic rollback runs whenever `docker compose up -d`, 15-container health polling, or zero-LLM smoke tests (`/health`, `/ready`, Streamlit `/_stcore/health`) fail:

1. Restores non-secret image reference keys in `.env` to `current.json`'s baseline SHA and digests.
2. Restores `/etc/ai-invoice-auditor/docker-compose.deploy.yml` and `/home/ubuntu/ai-invoice-auditor/docker-compose.deploy.yml` from the baseline snapshot.
3. Runs `docker compose up -d --no-build --remove-orphans` and verifies all 15 containers + smoke tests pass.
4. Clearly distinguishes outcomes:
   - `DEPLOY_RESULT=ROLLED_BACK` (exit `10`): rollback succeeded, stack is healthy, workflow still fails to alert the operator.
   - `DEPLOY_RESULT=ROLLBACK_FAILED` (exit `20`): rollback failed, stack requires manual intervention.
5. **Database Migration Caveat**: Container image rollback does **not** reverse incompatible PostgreSQL schema changes in `ai-invoice-auditor_postgres_data`. Keep schema changes backward-compatible (expand-and-contract) and snapshot `pg_dump` before destructive DDL.

---

## 12. Troubleshooting

| Symptom | Likely Cause | Resolution |
|---|---|---|
| `NO_SUCH_DOCUMENT` / `AccessDeniedException` on `SendCommand` | Custom SSM document not created or IAM policy still references old document | Create `AIInvoiceAuditor-DeployRelease` and update `InvoiceAuditorDeploymentPolicy` |
| `unauthorized` / `denied` on `docker pull` inside SSM | `root` has no Docker GHCR login (`/root/.docker/config.json` missing) | Re-run `bootstrap_ec2.sh` or `sudo docker login ghcr.io` with `read:packages` token |
| `DEPLOY_RESULT=STALE_REJECTED` | Older `auto` CI run finished after a newer release | Expected protection; use `workflow_dispatch` (`manual`) if intentional rollback is desired |
| `DEPLOY_RESULT=LOCK_CONTENTION` | Another deployment holds `/var/lib/ai-invoice-auditor/deploy/deploy.lock` | Wait for active deployment to complete and re-run |
| `SSM Agent Unavailable` on running EC2 | Instance still booting or `amazon-ssm-agent` stopped | Check `sudo systemctl status snap.amazon-ssm-agent.amazon-ssm-agent.service` on EC2 |

---

## 13. Security Limitations

- **Single-Host Docker Socket Trust**: `docker compose` runs as `root` via SSM; anyone with `sudo` or `docker` group membership on EC2 already has root-equivalent control over containers. Bootstrap protects `/opt/ai-invoice-auditor`, `/etc/ai-invoice-auditor`, and `/var/lib/ai-invoice-auditor` from unprivileged `ubuntu` modification.
- **GitHub Repository Trust**: OIDC trust is scoped to `refs/heads/main`; branch protection on `main` (requiring PR review and `CI Status Gate`) is mandatory so unreviewed code cannot reach deployment.
- **Zero-Cost Exposure Model**: Orchestrator (`127.0.0.1:8000`) and Streamlit (`8501`) are accessed via SSH port forwarding as designed rather than public ALB/TLS ingress.

---

## 14. Cost Considerations

- **Zero Additional AWS Services**: No ECR, S3, CodeDeploy, NAT Gateway, or ALB is required.
- **Stopped EC2 Conservation**: Stopped-instance skips consume 0 EC2 compute hours and 0 SSM charges (`ssm:SendCommand` on standard instances is free).
- **Disk Hygiene**: `deploy.sh` prunes old unreferenced `ai-invoice-auditor-*` images while retaining both `current` and `previous` known-good images and never pruning persistent volumes (`postgres_data`, `qdrant_data`, `redis_data`, `app_storage`).
- **Zero LLM Quota Usage**: Smoke tests hit only `/health`, `/ready`, and `/_stcore/health`, consuming 0 Gemini/LiteLLM tokens.
