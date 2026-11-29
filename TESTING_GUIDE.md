# Testing Guide — AI Invoice Auditor

This guide outlines the commands and expected results for running unit tests, integration tests, protocol verifications, and Docker Compose deployment checks.

---

## 1. Automated Test Suite Execution

Run the complete automated test suite covering all 26 test cases:

```bash
cd invoice_auditor
PYTHONPATH=. .venv/bin/pytest -v tests/
```

Or using the built-in runner:
```bash
PYTHONPATH=. .venv/bin/python run_tests.py
```

### Expected Output:
```text
======================= 26 passed, 13 warnings in 1.75s ========================
```

---

## 2. Test Coverage Breakdown

| Category | Test Module | Verification Scope | Status |
|---|---|---|---|
| **A2A Protocol** | `test_a2a_communication.py` | Agent Card publishing, task dispatch, translation task, ERP comparison task, reporting task | PASSED |
| **Database Persistence** | `test_database_persistence.py` | Invoice master record, line items, discrepancies, human feedback history, audit reports | PASSED |
| **RAI Guardrails** | `test_hashing_and_guardrails.py` | SHA-256 duplicate checking, violence keyword detection, prompt injection interception, output guard, context sanitization | PASSED |
| **Human-in-the-Loop** | `test_human_review_and_revalidation.py` | Graph pause on discrepancy, feedback submission, original value preservation, checkpoint resume, revalidation with effective values | PASSED |
| **Invoice Workflow** | `test_invoice_workflow.py` | Full approval workflow, duplicate detection & immediate short-circuiting | PASSED |
| **LiteLLM Gateway** | `test_litellm_gateway.py` | Model aliases mapping, completion generation, 1536-dim embedding vector output | PASSED |
| **MCP Tools** | `test_mcp_tools.py` | Document extraction & parsing, language translation & cache, ERP & discrepancy calculations, chunking & reranking, HTML/JSON reporting | PASSED |
| **Query & RAG** | `test_query_and_rag.py` | Structured query routing to SQL repository, open-ended question routing to RAG, reflection scoring, guardrail blocking | PASSED |

---

## 3. Live Docker Compose Verification Checks

### Check 1: Clean Machine Startup
```bash
docker compose down -v && docker compose up --build -d && docker compose ps
```
**Expected Outcome**: All 15 containers report `healthy` or `running`.

### Check 2: Service Health Checks
```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:4000/health/liveliness
curl -fsS http://localhost:8501/_stcore/health
```
**Expected Outcome**: All return HTTP status `200` with JSON status `healthy`.

### Check 3: End-to-End Invoice Ingestion
Upload an invoice through the API:
```bash
curl -X POST http://localhost:8000/invoices/upload \
  -F "file=@/app/storage/incoming/sample_invoice.pdf"
```
**Expected Outcome**: Returns HTTP `200` with `invoice_id`, `thread_id`, and initial audit recommendation.

### Check 4: Data Durability Across Container Recreation
```bash
docker compose down && docker compose up -d
```
Verify existing records survive:
```bash
curl -fsS http://localhost:8000/invoices
```
**Expected Outcome**: All previously audited invoices remain intact in PostgreSQL.

### Check 5: Secret Safety in Built Images
```bash
docker history invoice_auditor-agent-orchestrator:latest --no-trunc | grep -E "AWS_|PASSWORD|SECRET|KEY"
```
**Expected Outcome**: Zero secrets appear in any image layer.
