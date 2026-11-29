# Continuous Integration Pipeline — AI Invoice Auditor (Phase 2)

This document describes the GitHub Actions CI architecture, testing strategy, security scanning policy, Docker build validation, caching, and branch protection requirements for the AI Invoice Auditor.

---

## 1. CI Architecture Overview

The pipeline is defined in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) and runs exclusively on **GitHub-hosted `ubuntu-latest` runners** with **zero paid services** and **no live LLM API calls**.

```
                  +--> code-quality (Ruff) -------------------------+
                  |                                                 |
                  +--> unit-tests (Pytest + Coverage) --------------+
                  |                                                 |
trigger           +--> integration-tests (PG + Redis + Qdrant) -----+--> ci-status
(push/PR/manual)  |                                                 |    (Branch Gate)
                  +--> dependency-security (pip-audit) -------------+
                  |                                                 |
                  +--> secret-scanning (Gitleaks) ------------------+
                  |                                                 |
                  +--> changes --> docker-build --> container-security
                                   (Buildx)         (Trivy)
```

---

## 2. Workflow Triggers & Controls

- **`push` to `main`**: Runs all jobs, including Docker builds and Trivy container scans.
- **`pull_request` targeting `main`**: Runs all mandatory checks (`code-quality`, `unit-tests`, `integration-tests`, `dependency-security`, `secret-scanning`). Docker builds (`docker-build` and `container-security`) run only when Dockerfiles, Compose files, `requirements.txt`, or application source directories change (`dorny/paths-filter`).
- **`workflow_dispatch`**: Allows manual execution from the GitHub Actions UI with an optional `run_docker_builds` boolean input (default `true`).
- **Least-Privilege Permissions**: `permissions: contents: read` at the workflow level.
- **Concurrency**: `group: ${{ github.workflow }}-${{ github.ref }}` with `cancel-in-progress: true` so superseded commits on a PR cancel stale runs immediately.
- **No `pull_request_target`**: Untrusted PR code is never executed with elevated permissions.

---

## 3. Jobs and Dependencies

| Job ID | Name | Dependencies | Timeout | Purpose |
|---|---|---|---|---|
| `changes` | Detect Relevant Changes | None | 5m | Path filter for conditional Docker builds on PRs |
| `code-quality` | Code Quality | None | 10m | Ruff lint (`ruff check .`) and format check on CI test modules |
| `unit-tests` | Unit Tests | None | 15m | Deterministic offline unit tests (`tests/unit/`) + `coverage.xml` artifact |
| `integration-tests` | Integration Tests | None | 20m | PostgreSQL 16, Redis 7, and Qdrant v1.11.0 service container tests (`tests/integration/`) |
| `dependency-security` | Dependency Security | None | 10m | `pip-audit` vulnerability scan on `requirements.txt` |
| `secret-scanning` | Secret Scanning | None | 10m | Gitleaks CLI scan across repository and full Git history |
| `docker-build` | Docker Build Validation | `changes` | 25m | Compose config validation + Buildx matrix (`app`, `litellm`) for `linux/amd64` |
| `container-security` | Container Vulnerability Scanning | `docker-build` | 20m | Trivy scan of built `app` and `litellm` images |
| `ci-status` | CI Status Gate | All 8 jobs | 5m | Stable final check for GitHub branch protection |

### How `ci-status` Handles Skipped vs. Failed Jobs
- Mandatory jobs (`changes`, `code-quality`, `unit-tests`, `integration-tests`, `dependency-security`, `secret-scanning`) **must** have `result == 'success'`.
- Conditional jobs (`docker-build`, `container-security`) **must** have `result == 'success'` or `result == 'skipped'`.
- If any job fails or is cancelled, `ci-status` exits `1`, blocking PR merge.

---

## 4. GitHub-Hosted Runner Lifecycle

Each job runs on an ephemeral `ubuntu-latest` VM:
1. Runner provisions a clean VM with Docker, Buildx, and Git pre-installed.
2. `actions/checkout` (pinned by commit SHA) clones the repository.
3. `actions/setup-python` installs Python `3.11` and restores the pip cache keyed on `requirements.txt` / `requirements-dev.txt`.
4. For `integration-tests`, GitHub Actions starts `postgres:16-alpine`, `redis:7-alpine`, and `qdrant/qdrant:v1.11.0` as service containers on `127.0.0.1`, waits for readiness, and applies `database/init/*.sql`.
5. On completion, the VM is destroyed; only explicitly uploaded artifacts (`coverage.xml`, `pip-audit-report.json`, 14-day retention) and Buildx/pip caches persist.

---

## 5. Testing & LLM Mocking Strategy

Tests are categorized with Pytest markers in `pytest.ini`:
- **`unit` (`tests/unit/`)**: Fast, deterministic, offline tests. `tests/unit/conftest.py` forces `APP_ENV=development`, `LLM_FALLBACK_ENABLED=true`, `LANGFUSE_ENABLED=false`, `HTTP_MAX_RETRIES=0`, and binds external URLs to closed local ports (`127.0.0.1:599xx`) at import time so module-level singletons fail fast without DNS/network delays.
- **`integration` (`tests/integration/`)**: Tests against live PostgreSQL 16 (schema initialization + `InvoiceRepository` round-trip), Redis 7 (`RedisManager` set/get/delete), and Qdrant (`QdrantClient` collection/upsert/search) using synthetic data and deterministic cleanup.
- **`e2e` (`tests/e2e/`)**: Reserved for full-stack multi-container workflows.
- **`live` (`tests/live/`)**: Opt-in live Gemini/LiteLLM tests (`pytest -v -m live tests/live/`). **Never** executed in default CI (`-m "not live and not integration and not e2e"`).

### Coverage Baseline
- Configured in `pyproject.toml` under `[tool.coverage.run]` and `[tool.coverage.report]`.
- Measured Phase 2 unit-test baseline: **65%** across 44 tests (`3474` statements).

---

## 6. Security Scanning Policy

All scanners are free, open-source, and require no paid accounts:
1. **Gitleaks (`v8.21.2`)**: Scans full Git history (`fetch-depth: 0`) with `--redact` so secrets are never printed to workflow logs. [`.gitleaks.toml`](../.gitleaks.toml) extends the default ruleset and allowlists only the two synthetic dummy test strings (`sk-1234567890abcdef1234...`) used to test log/trace redaction in `tests/unit/test_production_readiness.py` and `tests/unit/test_ci_coverage_gaps.py`. Any confirmed leak fails CI immediately.
2. **`pip-audit`**: Audits `requirements.txt` against PyPI/OSV vulnerability advisories, uploads `pip-audit-report.json` (14-day retention), and emits a GitHub Actions `::warning::` when advisories exist in pinned core frameworks (`langchain-core 0.3.86`, `langgraph 0.2.76`, `langgraph-checkpoint 2.1.2`, `langgraph-sdk 0.1.74`, `starlette 0.46.2` via `fastapi<0.116`). Upgrading those requires breaking major-version migrations (`langgraph 1.x`, `langchain-core 1.2.x`, `fastapi>=0.116`/`starlette 1.x`) and is deferred to a dedicated framework-upgrade phase; `Pillow>=13.0.0`, `pytest>=9.0.3`, and `setuptools>=84.1.0` have already been upgraded to eliminate all `CRITICAL` image CVEs.
3. **Trivy (`0.35.0`)**: Scans `invoice-auditor-app:ci` and `invoice-auditor-litellm:ci` with `--ignore-unfixed`:
   - `HIGH,MEDIUM` findings are reported as a non-blocking table for triage.
   - `CRITICAL` actionable (fixed) vulnerabilities fail the build (`exit-code: "1"`).

### Remediation Policy
- **Secrets**: Rotate compromised credentials immediately; never commit `.env`, `*.pem`, `*.key`, or `secrets/`.
- **Critical actionable CVEs**: Upgrade the affected base image or Python package before merging.
- **High/Medium CVEs**: Triage during scheduled maintenance; do not silently suppress with blanket ignores.

---

## 7. Docker Build & Caching Strategy

- **Active Images**: `docker-compose.yml` builds two custom images:
  1. `docker/app.Dockerfile` (`invoice-auditor-app:ci`) — shared across 11 Python services (`agent-orchestrator`, `mock-erp`, 5 MCP servers, 3 A2A agents, `streamlit-ui`).
  2. `docker/litellm.Dockerfile` (`invoice-auditor-litellm:ci`) — LiteLLM proxy gateway.
  *(Legacy single-service Dockerfiles in `docker/` are superseded by `app.Dockerfile`.)*
- **Target Platform**: `linux/amd64` initially. **Future consideration**: AWS Graviton (`linux/arm64`) multi-platform builds can be enabled in Phase 3+ via QEMU + `platforms: linux/amd64,linux/arm64` once ECR publishing is added.
- **Caching**:
  - Python pip cache via `actions/setup-python` (`cache: pip`).
  - Docker Buildx GitHub Actions cache (`type=gha,mode=max,scope=${{ matrix.image }}`).
- **No Registry Publishing**: `push: false` in Phase 2; ECR/GHCR publishing belongs to Phase 3 (CD).

---

## 8. Local Validation Commands

### Windows PowerShell (Ruff)
```powershell
py -m pip install -r requirements-dev.txt
py -m ruff check .
py -m ruff format --check tests/unit/conftest.py tests/unit/test_ci_coverage_gaps.py tests/integration/ tests/live/
py -m pip_audit -r requirements.txt --desc
```

### WSL2 Debian Docker (Unit Tests, Integration Tests, Compose, Builds)
```powershell
# Unit tests with coverage (isolated)
wsl -d Debian -- docker run --rm -u root -v /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main:/app -w /app invoice-auditor-app:latest bash -lc "/opt/venv/bin/pip install --quiet pytest-cov && /opt/venv/bin/python -m pytest -v tests/unit/ --cov --cov-report=term-missing"

# Integration tests (against running Compose stack)
wsl -d Debian -- docker exec agent-orchestrator pytest -v tests/integration/test_services_integration.py

# Validate Compose configurations
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker compose -f docker-compose.yml config -q && docker compose -f docker-compose.yml -f docker-compose.prod.yml config -q'

# Build individual images (one at a time due to 3 GB WSL2 RAM limit)
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker build -f docker/litellm.Dockerfile -t invoice-auditor-litellm:ci .'
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker build -f docker/app.Dockerfile -t invoice-auditor-app:ci .'
```

---

## 9. GitHub Repository & Branch Protection Settings

1. Go to **Repository → Settings → Branches → Add branch protection rule** for `main`.
2. Enable **Require a pull request before merging**.
3. Enable **Require status checks to pass before merging** and **Require branches to be up to date before merging**.
4. Select **`CI Status Gate`** (job `ci-status`) as the required status check (or select all individual mandatory jobs plus `CI Status Gate`).
5. No repository secrets are required for regular CI. Only add `GEMINI_API_KEY` if you later add a manual `workflow_dispatch` live-LLM test workflow.

---

## 10. Resource Usage & Cost Considerations

- **Public GitHub repositories**: GitHub-hosted `ubuntu-latest` runners are **free** (unlimited minutes).
- **Private repositories**: Free tier includes 2,000 minutes/month. Estimated usage per full run is ~6–10 minutes of runner time (with parallel jobs and `type=gha` / `pip` caching). Docs-only PRs skip `docker-build` and `container-security`, saving ~4–6 minutes per run.
- **Artifact storage**: `coverage.xml` and `pip-audit-report.json` are tiny (<100 KB) with 14-day retention.

---

## 11. Troubleshooting & Adding Future Jobs

- **Integration test DB connection failure**: Verify `database/init/*.sql` applied cleanly in the `Initialize PostgreSQL schemas` step.
- **Ruff failure on new code**: Run `py -m ruff check . --fix` and `py -m ruff format <file>` locally before pushing.
- **Adding a new CI job**: Add the job to `.github/workflows/ci.yml`, pin any third-party action by full 40-character commit SHA, set `timeout-minutes`, and add the job ID to `ci-status.needs` and its verification loop.
