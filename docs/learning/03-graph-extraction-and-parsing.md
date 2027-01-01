# Phase 3 — LangGraph, extraction, translation, and parsing

Spend 60 minutes tracing the first half of the audit graph. Your output for this phase is a sketch of how a document path becomes a structured invoice dictionary.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [orchestrator/graph/main_graph.py](../../orchestrator/graph/main_graph.py) · `build_invoice_graph` | Registers the nodes, wires the edges, and compiles the workflow with a checkpointer. Read the edges once before opening individual nodes. |
| 2 | [orchestrator/graph/state.py](../../orchestrator/graph/state.py) · `InvoiceGraphState` and [orchestrator/graph/edges.py](../../orchestrator/graph/edges.py) · `check_duplicate_decision` | Lists the fields that can accumulate during a run and shows the early exit for a duplicate. Nodes return partial state updates. |
| 3 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `monitor_node` and `extractor_node` | Checks the checksum, ignores the worker’s own preclaimed invoice record, identifies the document type, and dispatches extraction. |
| 4 | [orchestrator/clients/mcp_client.py](../../orchestrator/clients/mcp_client.py) · `call_tool` and [mcp_servers/base_mcp.py](../../mcp_servers/base_mcp.py) · `register_tool`, `_execute_tool` | Walks you from an orchestrator tool call to a named handler. The app’s HTTP route for this call is `/tools/call`. It sends a name and arguments and decodes the result envelope. |
| 5 | [mcp_servers/document_mcp/server.py](../../mcp_servers/document_mcp/server.py) · `detect_document_type`, `extract_pdf_text`, `extract_docx_text`, `perform_ocr` | Implements file-format-specific text extraction. Look for pdfplumber, DOCX paragraph/table reads, and Tesseract-backed OCR. |
| 6 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `translation_node`, [orchestrator/clients/a2a_client.py](../../orchestrator/clients/a2a_client.py) · `send_task`, then [agents/base_a2a.py](../../agents/base_a2a.py) · `_setup_routes` | Shows how the graph sends an HTTP task through `/tasks/send` and how the server invokes the registered specialist handler. |
| 7 | [agents/translation/server.py](../../agents/translation/server.py) · `handle_translation_task`, [mcp_servers/translation_mcp/server.py](../../mcp_servers/translation_mcp/server.py) · `translate_to_english`, and [cache/translation_cache.py](../../cache/translation_cache.py) | Follows text from the specialist to the tool. The tool checks the cache, detects language when requested, passes English through, and can use LiteLLM for translation. |
| 8 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `parsing_node`, [mcp_servers/document_mcp/server.py](../../mcp_servers/document_mcp/server.py) · `parse_invoice_fields`, `_rule_based_fallback_parse`, and [shared/schemas/invoice.py](../../shared/schemas/invoice.py) | The parse tool requests JSON, normalizes the result, and can fall back to a deterministic parser. The schema file provides a reference for the expected data shape. Follow the actual parser return to see what is applied at runtime. |

## Trace one invoice through the graph

| Graph step | Read from state | Added or updated in state |
| --- | --- | --- |
| `monitor` | File path and invoice ID, plus the checksum when supplied | Checksum, document type, duplicate result |
| `extractor` | File path and document type | `raw_extracted_text` and `extraction_method` |
| `translation` | Raw text | `translated_text`, `source_language`, and `translation_confidence` |
| `parsing` | Translated text or raw text | `extracted_data` containing invoice headers and line items |

A searchable PDF usually goes through pdfplumber. A PDF without extractable text can go through OCR. Once text exists, the translation node sends a specialist task. The parsing node then calls the document MCP tool and may make extra translation calls for individual descriptions based on its language and character checks. A model-produced JSON object is decoded and normalized inside `parse_invoice_fields`. Invalid JSON or conversion errors can take the deterministic fallback.

When reading across a service boundary, follow the actual route and handler registration. A2A means Agent-to-Agent and MCP means Model Context Protocol. This checkout implements specialist tasks and tool dispatch as FastAPI wrappers. The translation task arrives via A2A `/tasks/send` and the specialist sends a named tool request to translation MCP `/tools/call`. Some development fallbacks call Python handlers directly.

## Practice and interview check

1. On paper, provide `file_path` for an image invoice. Write its state after extraction, then write a plausible mocked Spanish translation result and the fields you expect after parsing.
2. Read [test_invoice_workflow.py](../../tests/unit/test_invoice_workflow.py) · `sample_invoice_file` and `test_invoice_workflow_full_approval`. The fixture places synthetic text in a file with a `.pdf` suffix. Explain which fallback paths this can exercise and what additional evidence would establish OCR behavior on an actual scan.
3. Answer “How does LangGraph coordinate services?” Define the role of state and conditional edges, then trace one MCP tool call and one A2A task request using exact function names.
4. Answer “How do you handle malformed model output?” Follow JSON decoding and numeric normalization to the parser fallback. Explain which fields can still be missing afterward and where validation takes over.

[Phase 2](02-ingestion-and-background-jobs.md) · Next · [Phase 4 — Validation, ERP, and recommendations](04-validation-erp-and-recommendations.md)
