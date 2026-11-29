# Implementation Status & Known Limitations

## 1. Implemented Functionality

1. **Invoice Ingestion & Monitoring**: Filesystem watcher monitoring incoming directory with SHA-256 duplicate calculation and routing.
2. **Document Extraction & OCR**: Text extraction from PDF (pdfplumber), DOCX (python-docx), and scanned images (Tesseract OCR). Structured field parsing.
3. **Multilingual Translation**: Language detection, translation into English, and confidence scoring via Google ADK Translation Agent.
4. **Deterministic Validation**: Line-item calculation validation, tax arithmetic check, and completeness checks against configurable rules in `configs/rules.yaml`.
5. **Business Validation (Mock ERP)**: Cross-verification of invoice line items, unit prices, quantities, and currencies against ERP Purchase Orders through Mock ERP HTTP API.
6. **Discrepancy Detection & Reporting**: Discrepancy calculation with severity classifications (`INFO`, `WARNING`, `CRITICAL`), recommendation determination (`APPROVE`, `MANUAL_REVIEW`, `REJECT`), and generation of JSON and HTML reports.
7. **Human-in-the-Loop Workflow**: Review task persistence, pending review listings, approval, rejection, and field correction submission without overwriting original raw extractions (`INSERT` into `audit.human_feedback`), workflow resumption via LangGraph checkpoint, and revalidation with effective values.
8. **RAG & Query Routing**:
   - Structured questions (totals, counts, status) routed directly to safe PostgreSQL repository.
   - Open-ended questions routed to Qdrant vector retrieval, augmentation with reranking, context-grounded generation via LiteLLM, and reflection evaluation (RAG Triad) with bounded retries.
9. **Responsible AI Guardrails (RAI)**: Input length validation, violence-related language detection, prompt injection scanning, untrusted retrieved context sanitization, and output safety checks.
10. **Caching**: Redis translation cache and RAG question-answer cache with deterministic cache keys and output guardrail validation.
11. **Streamlit UI**: Complete 5-page interface (Dashboard, Invoices, Human Review, Audit Reports, and Ask Questions/RAG).

---

## 2. Services Created

1. `agent-orchestrator`: Primary FastAPI and LangGraph orchestrator (Port 8000).
2. `mock-erp`: FastAPI enterprise master data service (Port 8001 / internal 8000).
3. `litellm`: Dedicated model gateway proxy with model aliases (Port 4000).
4. `document-mcp`: Document processing MCP server (Port 8101).
5. `translation-mcp`: Translation MCP server (Port 8102).
6. `validation-erp-mcp`: Validation and ERP MCP server (Port 8103).
7. `rag-mcp`: Vector indexing and semantic retrieval MCP server (Port 8104).
8. `reporting-audit-mcp`: Audit reporting and recommendation MCP server (Port 8105).
9. `translation-agent`: Google ADK specialist translation agent (Port 9001).
10. `business-validation-agent`: Google ADK specialist business validation agent (Port 9002).
11. `reporting-agent`: Google ADK specialist reporting agent (Port 9003).
12. `streamlit-ui`: Streamlit auditor console (Port 8501).
13. `postgres`: PostgreSQL 16 durable database (Port 5432).
14. `qdrant`: Qdrant vector database (Port 6333).
15. `redis`: Redis 7 cache (Port 6379).

---

## 3. Verification & Live Features

- **Automated Tests**: 26 out of 26 tests passing (`pytest tests/` and `python run_tests.py`).
- **Offline / Mock Resilience**: All services gracefully fall back to deterministic mock generators and local seed repositories when external cloud credentials or live network endpoints are unavailable during unit testing.
- **Features Requiring External AWS Bedrock Credentials**:
  - Live Amazon Nova Lite model inference (`amazon.nova-lite-v1:0`).
  - Live Cohere Command R+ model inference (`cohere.command-r-plus-v1:0`).
  - Live Amazon Titan Text Embeddings (`amazon.titan-embed-text-v2:0`).
  - Note: These require configuring valid `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_REGION` in `.env`.
- **Known Limitations & Genuine Unresolved Conflicts**:
  - **In-process LiteLLM vs. Dedicated Gateway**: As noted in the handover analysis, the earlier extension PDF mentions in-process LiteLLM while the later transformation instructions explicitly mandate a dedicated LiteLLM gateway. This codebase follows the explicit transformation instructions by deploying a dedicated LiteLLM gateway container with model aliases.
  - **Mailbox Ingestion**: As specified, mailbox monitoring is implemented via filesystem directory polling (`INCOMING_DIR`), avoiding live external email server dependencies.
