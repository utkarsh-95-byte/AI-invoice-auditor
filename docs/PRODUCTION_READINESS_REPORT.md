# Production Readiness Report — AI Invoice Auditor (Phase 1)

## 1. Architecture Overview

The AI Invoice Auditor is a 15-container microservice agentic AI application combining:
- **LangGraph Orchestrator** (`agent-orchestrator`, port `8000`): FastAPI service running the main invoice auditing state graph (`monitor -> extractor -> translation -> parsing -> validate_data -> validate_business -> generate_recommendation -> [human_review -> revalidate] -> report -> indexing`), the RAG/Query subgraph, and the `InvoiceWatcher` background directory poller.
- **Google ADK Specialist Agents (A2A)** (`9001–9003`): `translation-agent`, `business-validation-agent`, and `reporting-agent` communicating over HTTP (`/tasks/send`, `/.well-known/agent.json`).
- **Model Context Protocol (MCP) Servers** (`8101–8105`): `document-mcp`, `translation-mcp`, `validation-erp-mcp`, `rag-mcp`, and `reporting-audit-mcp` exposing typed tools via Streamable HTTP and JSON-RPC 2.0.
- **LiteLLM Gateway** (`litellm`, port `4000`): Centralized LLM proxy routing model aliases (`invoice-reasoning`, `invoice-translation`, `rag-generation`, `rag-evaluation`, `invoice-embedding`) to Google Gemini API.
- **Mock ERP** (`mock-erp`, port `8001` dev / `8000` internal): Authoritative HTTP boundary for Purchase Orders, Vendors, and SKUs.
- **Data Stores**:
  - **PostgreSQL 16** (`postgres`): Durable system of record (`langgraph`, `erp`, `audit` schemas).
  - **Qdrant** (`qdrant`): Derived vector index, rebuildable from PostgreSQL via `POST /query/rebuild-index`.
  - **Redis 7** (`redis`): Ephemeral cache for translations and RAG responses.
- **Frontend** (`streamlit-ui`, port `8501`): Interactive Auditor Console for uploads, human-in-the-loop review, reports, and RAG Q&A.

---

## 2. Service Responsibilities and Dependencies

| Service | Responsibility | Direct Dependencies |
|---|---|---|
| `postgres` | Durable audit, ERP, and LangGraph checkpoint storage | `postgres_data` volume |
| `redis` | Translation & RAG response caching | `redis_data` volume |
| `qdrant` | Vector similarity search for RAG | `qdrant_data` volume |
| `litellm` | LLM & embedding gateway (Gemini API) | `GEMINI_API_KEY`, `LITELLM_MASTER_KEY` |
| `mock-erp` | PO, Vendor, and SKU master data API | `postgres` |
| `document-mcp` | PDF/DOCX/OCR extraction & SHA-256 checksums | `litellm`, `app_storage` |
| `translation-mcp` | Language detection & translation | `redis`, `litellm` |
| `validation-erp-mcp` | Deterministic & ERP tolerance validation | `mock-erp` |
| `rag-mcp` | Document chunking, embeddings, Qdrant retrieval | `qdrant`, `litellm` |
| `reporting-audit-mcp` | JSON & HTML audit report generation | None |
| `translation-agent` | A2A specialist agent for translation | `translation-mcp` |
| `business-validation-agent` | A2A specialist agent for ERP validation | `validation-erp-mcp` |
| `reporting-agent` | A2A specialist agent for report synthesis | `reporting-audit-mcp` |
| `agent-orchestrator` | Main LangGraph orchestrator, REST API, watcher | `postgres`, `redis`, `qdrant`, `mock-erp`, A2A agents, MCPs, `litellm` |
| `streamlit-ui` | Web UI for auditors | `agent-orchestrator` |

---

## 3. Startup Commands (Windows 11 + WSL2 Debian)

### Development Mode
```powershell
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker compose up -d'
```

### Production Mode
```powershell
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d'
```

### Health & Logs
```powershell
wsl -d Debian -- docker compose -f /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main/docker-compose.yml ps
wsl -d Debian -- bash -lc 'curl -fsS http://localhost:8000/health && echo "" && curl -fsS http://localhost:8000/ready'
wsl -d Debian -- docker logs agent-orchestrator --tail 50
```

### Safe Shutdown
```powershell
wsl -d Debian -- bash -lc 'cd /mnt/c/Users/hp/Desktop/capstone-2-invoice_auditor-2-main && docker compose down'
```

---

## 4. Environment Variable Requirements

See `.env.example` for the complete template. Key production variables:
- `APP_ENV=production` and `DEBUG=false`
- `POSTGRES_PASSWORD`: Must be a strong non-default password (startup fails if left as `postgres_secure_pass`).
- `LITELLM_MASTER_KEY`: Must be a strong non-default key (startup fails if left as `sk-litellm-master-key`).
- `GEMINI_API_KEY`: Required by `litellm` for live LLM/embedding calls.
- `LLM_FALLBACK_ENABLED=false`: Ensures production surfaces real LLM errors instead of returning simulated responses.
- `API_AUTH_KEY`: Recommended in production; enforces `X-API-Key` header on all non-health endpoints.
- `CORS_ALLOWED_ORIGINS`: Comma-separated explicit origins (e.g., `http://localhost:8501`).
- `MAX_UPLOAD_SIZE_MB` (default `25`), `ALLOWED_UPLOAD_EXTENSIONS`, `RATE_LIMIT_RPM` (default `60`).

---

## 5. Secret Management Instructions

- Never commit `.env`, `*.pem`, `*.key`, or `secrets/` (excluded in `.gitignore` and `.dockerignore`).
- **File-based secret injection**: `shared/config/settings.py` supports `<VAR>_FILE` (e.g., `POSTGRES_PASSWORD_FILE=/run/secrets/pg_pass`, `LITELLM_MASTER_KEY_FILE`, `GEMINI_API_KEY_FILE`, `API_AUTH_KEY_FILE`, `LANGFUSE_SECRET_KEY_FILE`) for Docker/Kubernetes/CI secret mounts.
- **Log & Trace Redaction**: `observability/redaction.py` automatically masks `sk-...`, `AKIA...`, and `password/secret/key/token/auth` values in structured JSON logs and LangFuse metadata.
- **GitHub Actions Readiness**: Use GitHub Repository/Environment Secrets for `GEMINI_API_KEY`, `POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`, and `API_AUTH_KEY` in future CI/CD workflows.

---

## 6. Docker Configuration

- **`docker/app.Dockerfile`**: Multi-stage `python:3.11-slim` build (builder + runtime), non-root `appuser` (UID 1000), `--chown=appuser:appuser` copy, `STOPSIGNAL SIGTERM`, `--timeout-graceful-shutdown 15`, compatible with `linux/amd64` and `linux/arm64`.
- **`docker/litellm.Dockerfile`**: Non-root `litellmuser` (UID 1000), `STOPSIGNAL SIGTERM`, built-in healthcheck.
- **`docker-compose.prod.yml`**: Production override that removes all internal port exposures (exposing only `8000` and `8501`), removes source-code bind mounts, enforces memory limits, enables `json-file` log rotation (`10m` x 3), sets `no-new-privileges:true`, and configures `stop_grace_period: 20s`.

---

## 7. Testing Instructions

```powershell
# Full suite (includes live Postgres/Qdrant/LiteLLM integration)
wsl -d Debian -- docker exec agent-orchestrator pytest -v tests/

# Fast unit, security, config, and reliability suite (no live LLM calls)
wsl -d Debian -- docker exec agent-orchestrator pytest -v tests/unit/test_production_readiness.py tests/unit/test_hashing_and_guardrails.py
```

---

## 8. Security Considerations

- **API Auth & Rate Limiting**: Optional `X-API-Key` authentication and sliding-window rate limiting on `/invoices/upload` and `/query`.
- **Upload & Path Traversal Hardening**: `POST /invoices/upload` sanitizes filenames, enforces `ALLOWED_UPLOAD_EXTENSIONS` and `MAX_UPLOAD_SIZE_MB`, and verifies resolved destination path. `GET /reports/{invoice_id}/*` and `GET /invoices/{invoice_id}` validate `invoice_id` against `^[A-Za-z0-9_-]{1,128}$`.
- **Security Headers & CORS**: Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and explicit CORS origins.
- **Agentic AI Guardrails**: `GuardrailService` enforces input length/violence/prompt-injection checks, sanitizes retrieved context markers, and validates LLM outputs.

---

## 9. Troubleshooting & Known Limitations

- **Startup fails with `ValueError` in production**: Ensure `POSTGRES_PASSWORD` and `LITELLM_MASTER_KEY` are changed from defaults and `DEBUG=false`.
- **PostgreSQL `database/init/*.sql` skipped or permission denied on first boot**: Ensure `database/init` has mode `755` (`rwxr-xr-x`) and `database/init/*.sql` files have mode `644` (`rw-r--r--`) so the `postgres` user in `postgres:16-alpine` can traverse and read `/docker-entrypoint-initdb.d/*.sql`.
- **WSL2 RAM constraint (3 GB)**: Avoid parallel `docker compose build` across unrelated services; use `docker-compose.prod.yml` memory limits (`litellm` set to `768M`).
- **Known Limitations**:
  - Rate limiting is in-memory per orchestrator instance (sufficient for single-replica deployment; use Redis-backed rate limiting for multi-replica horizontal scaling).
  - Inter-service MCP/A2A HTTP calls on the private Docker network are unauthenticated (rely on Docker network isolation in single-host Compose).
  - `InvoiceWatcher` polls local/volume filesystem every 5s and delegates through the same atomic `InvoiceProcessor` (`claim_invoice_for_processing` + Redis distributed locks) as `POST /invoices/upload`; in multi-replica cloud deployments, replace local polling with an object-storage event queue or run watcher as a single worker.

---

## 10. Future Deployment Prerequisites (Phase 2+)

1. Provision cloud container registry and CI/CD secrets (`GEMINI_API_KEY`, `POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`, `API_AUTH_KEY`).
2. Configure TLS termination (reverse proxy / load balancer) in front of `agent-orchestrator` (`8000`) and `streamlit-ui` (`8501`).
3. Back up `postgres_data` and `app_storage` volumes regularly; `qdrant_data` can be rebuilt at any time via `POST /query/rebuild-index`.
