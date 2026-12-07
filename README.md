# AI Invoice Auditor — Containerized Multilingual Agentic AI System

An end-to-end, production-ready multilingual invoice auditing and validation platform. Built with **LangGraph**, **Google ADK** specialist agents, **Agent-to-Agent (A2A)** protocol, **Model Context Protocol (MCP)**, **LiteLLM Gateway** (Gemini API model aliases), **PostgreSQL 16**, **Qdrant**, **Redis**, and a **Streamlit** frontend.

---

## 1. System Architecture Highlights

- **LangGraph Primary Orchestrator** (`agent-orchestrator`): Coordinates invoice monitoring, duplicate detection, parsing, validation, human-in-the-loop reviews, revalidation, report persistence, and vector indexing.
- **Google ADK Specialist Agents (3)**: Independent specialist agents exposed over standardized A2A protocol:
  1. `translation-agent` (port 9001)
  2. `business-validation-agent` (port 9002)
  3. `reporting-agent` (port 9003)
- **Model Context Protocol (MCP) Servers (5)**: Dedicated microservices exposing typed tool interfaces via Streamable HTTP / JSON-RPC:
  1. `document-mcp` (port 8101)
  2. `translation-mcp` (port 8102)
  3. `validation-erp-mcp` (port 8103)
  4. `rag-mcp` (port 8104)
  5. `reporting-audit-mcp` (port 8105)
- **Centralized LLM Gateway (LiteLLM)**: Dedicated container proxying all model calls to Gemini API with model aliases (`invoice-reasoning`, `invoice-translation`, `rag-generation`, `rag-evaluation`, `invoice-embedding`).
- **Data Durability & Boundaries**:
  - **PostgreSQL 16**: Durable system of record with 3 isolated schemas (`langgraph`, `erp`, `audit`).
  - **Qdrant**: Derived vector store, 100% rebuildable from PostgreSQL via `POST /query/rebuild-index`.
  - **Redis 7**: Ephemeral cache for translations and RAG query responses.
  - **Mock ERP**: Sole boundary for ERP records over HTTP (`http://mock-erp:8000`).
- **Security & Guardrails**:
  - Responsible AI (RAI) input/output guardrails for violence detection, prompt injection defense, and retrieved context sanitization.
  - Upload extension/size validation, path traversal protection, security headers, configurable CORS, rate limiting, and optional `X-API-Key` authentication (`API_AUTH_KEY`).
  - File-based secret injection (`*_FILE` environment variables) and automatic log/trace secret redaction.

---

## 2. Quick Start & Startup Commands

### Prerequisites
- Docker & Docker Compose v2+ (on Windows 11 + WSL2 Debian, prefix commands with `wsl -d Debian -- bash -lc '...'`)
- Python 3.11+ (for local non-Docker runs)

### 1. Environment Configuration
Copy the configuration template:
```bash
cp .env.example .env
```
Edit `.env` to supply your `GEMINI_API_KEY`, strong `POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`, and optionally `API_AUTH_KEY` for production.

### 2. Development Mode (Docker Compose)
Start the 15-container development stack (exposes all service ports and mounts source code):
```bash
docker compose up --build -d
```

### 3. Production Mode (Docker Compose Override)
Before first boot on Linux hosts, ensure PostgreSQL init directory/file permissions allow the non-root `postgres` user to read them:
```bash
chmod 755 database database/init
chmod 644 database/init/*.sql
```
Start the hardened production stack (internal-only DBs/MCPs/agents, resource limits, log rotation, no code bind mounts, fail-fast startup validation):
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

### 4. Health, Logs, and Shutdown
```bash
# Check container status
docker compose ps

# Check orchestrator liveness & readiness
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready

# View structured JSON logs
docker compose logs -f agent-orchestrator

# Stop containers safely (preserves persistent volumes)
docker compose down
```

---

## 3. Automated Testing & CI Pipeline

Run the full unit test suite inside the `agent-orchestrator` container:
```bash
docker exec agent-orchestrator pytest -v tests/unit/
```
Run integration tests against PostgreSQL, Redis, and Qdrant:
```bash
docker exec agent-orchestrator pytest -v tests/integration/
```
Run Ruff linting locally:
```bash
pip install -r requirements-dev.txt
ruff check .
```
For full CI/CD architecture, GitHub Actions jobs, security scanning policy, and branch protection setup, see [docs/CI_PIPELINE.md](docs/CI_PIPELINE.md).
For GHCR image publishing and standalone Compose deployment (`docker-compose.deploy.yml`), see [docs/CONTAINER_REGISTRY.md](docs/CONTAINER_REGISTRY.md).
For Phase 5 automated Continuous Deployment to AWS EC2 (GitHub OIDC, restricted AWS SSM Command document, digest pinning, automatic rollback, and stopped-instance handling), see [docs/CONTINUOUS_DEPLOYMENT.md](docs/CONTINUOUS_DEPLOYMENT.md).

### Continuous Deployment Architecture (Phase 5)

- **Immutable Artifact Promotion**: Verified `linux/amd64` Docker images built in `docker-build` are scanned by Trivy in `container-security` and promoted directly to GHCR without rebuilding.
- **Keyless AWS Authentication**: GitHub Actions authenticates to AWS via OIDC (`InvoiceAuditorGitHubDeployRole`) with zero static AWS keys.
- **Restricted SSM Execution**: Deployments run via the custom `AIInvoiceAuditor-DeployRelease` SSM document (`ENV_VAR` parameter interpolation, no `AWS-RunShellScript`), invoking the root-owned `/opt/ai-invoice-auditor/bin/deploy.sh` with `flock` locking, zero-LLM smoke checks, and automatic rollback on failure.
- **Stopped-Instance Safe**: When EC2 is stopped to conserve credits, automatic deployments safely skip without starting the instance and provide manual `workflow_dispatch` instructions.

---

## 4. Service Endpoints Reference

| Service | Dev Port | Prod Access | Purpose |
|---|---|---|---|
| Streamlit UI | 8501 | Exposed (`8501`) | Auditor Console & Human Review |
| Agent Orchestrator | 8000 | Exposed (`8000`) | FastAPI & LangGraph Workflows |
| Mock ERP Service | 8001 | Internal only | ERP PO & SKU Master Data |
| LiteLLM Gateway | 4000 | Internal only | Model Proxy & Aliases |
| Translation Agent | 9001 | Internal only | Google ADK Translation Agent |
| Business Validation Agent | 9002 | Internal only | Google ADK Business Validation Agent |
| Reporting Agent | 9003 | Internal only | Google ADK Reporting Agent |
| Document MCP | 8101 | Internal only | File Extraction & OCR Tools |
| Translation MCP | 8102 | Internal only | Translation Tools |
| Validation & ERP MCP | 8103 | Internal only | ERP Comparison Tools |
| RAG MCP | 8104 | Internal only | Chunking & Vector Search Tools |
| Reporting & Audit MCP | 8105 | Internal only | HTML/JSON Report Tools |
| PostgreSQL 16 | 5433 | Internal only | Durable Database System of Record |
| Qdrant | 6333 | Internal only | Vector Embeddings Store |
| Redis 7 | 6379 | Internal only | Ephemeral Response Cache |
