# Phase 2 — Uploads, deduplication, and background jobs

Spend 60 minutes following one upload until the worker enters LangGraph. For this phase, pretend the user uploads a synthetic file named `invoice-demo.pdf`.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [streamlit_ui/pages/2_Invoices.py](../../streamlit_ui/pages/2_Invoices.py) · upload expander and the status callback | Sends the selected file and displays upload progress, duplicate details, and audit results. |
| 2 | [streamlit_ui/api_client.py](../../streamlit_ui/api_client.py) · `upload_invoice`, `get_invoice_status`, `poll_invoice_until_complete` | Builds the multipart HTTP request and polls for the result. On a terminal or review status, it tries to fetch the full invoice. |
| 3 | [orchestrator/api/invoices.py](../../orchestrator/api/invoices.py) · `_sanitize_upload_filename`, `upload_invoice`, `get_invoice_status` | Sanitizes file names, validates extension and size, returns 202 for a new claim or 200 for a duplicate, and exposes stored processing status. |
| 4 | [orchestrator/services/invoice_processor.py](../../orchestrator/services/invoice_processor.py) · `submit_upload`, `submit_file`, `_enqueue_job`, `_process_job` | Centralizes intake. Claims the document, hands work to a thread pool, and invokes the graph with an invoice ID and thread ID. |
| 5 | [orchestrator/persistence/repositories/invoice_repository.py](../../orchestrator/persistence/repositories/invoice_repository.py) · `claim_invoice_for_processing` and [003_audit_tables.sql](../../database/init/003_audit_tables.sql) · `file_checksum` | Shows the conflict-safe PostgreSQL claim and the unique constraint it relies on. The repository also has a process-local fallback. |
| 6 | [cache/redis_client.py](../../cache/redis_client.py) · `acquire_lock`, `release_lock`, `is_locked` and [orchestrator/watcher.py](../../orchestrator/watcher.py) · `poll_once`, `_trigger_workflow` | Shows the checksum and worker-lock mechanism and the second entry point. The watcher polls and submits paths through the same processor. |
| 7 | [orchestrator/services/invoice_processor.py](../../orchestrator/services/invoice_processor.py) · `recover_interrupted_jobs`, `reconcile_if_stale` | Handles in-flight records after restart and stale records seen via the status/detail endpoints. |

## Trace the data and the two entry points

1. The UI sends file bytes to `POST /invoices/upload`. FastAPI reads at most the configured byte limit plus one and validates the upload. `submit_upload` computes SHA-256 from the bytes. The checksum identifies exact file content, so renaming the file preserves the checksum.
2. The processor tries a short-lived Redis checksum lock and claims the invoice in the repository. If the claim belongs to a previous submission, the response points to the existing invoice. For a fresh claim, the processor marks the path as claimed, writes to a temporary file, and atomically renames it into the incoming directory before queueing a worker.
3. The filesystem route starts with `InvoiceWatcher.poll_once`. It skips temporary, seen, or claimed paths and delegates remaining files to `submit_file`. That method checks the path and calculates the file checksum before trying its repository claim. API re-upload can retry an eligible `FAILED` record. The watcher uses `allow_retry_failed=False`.
4. The worker uses an invoice-specific run lock, sets `PROCESSING`, and invokes the graph with the file path, checksum, trace ID, and invoice ID. `configurable.thread_id` identifies the graph checkpoint. A worker exception marks the repository record `FAILED`.
5. The UI polls `GET /invoices/{invoice_id}/status` and fetches details when polling resolves. An upload acknowledgement means the submission was accepted. A UI polling `TIMEOUT` is a client-side result, while stale reconciliation can change an old in-flight record with no active worker to `FAILED`. Startup recovery can requeue an interrupted record with an available source file.

Remember the identifiers. `invoice_id` identifies the audit record, `job_id` currently repeats `invoice_id` in responses, `thread_id` selects graph state, and `file_checksum` is the duplicate key. A process-local lock or repository fallback only coordinates within the process that owns it.

## Practice and interview check

- Draw a timeline for two uploads of the same bytes under different filenames. Mark the point where one obtains the claim and where the second can return the existing invoice. Then repeat with the watcher as the second caller.
- In [test_async_dedup_and_resilience.py](../../tests/unit/test_async_dedup_and_resilience.py), read `test_async_upload_returns_promptly_even_during_slow_translation` first. Then read `test_concurrent_duplicate_uploads_execute_workflow_only_once`, `test_watcher_and_api_race_condition_prevented`, and `test_startup_interrupted_recovery_and_stale_reconciliation`. For each, identify the patched boundary and the assertion that proves the intended behavior within the test.
- Interview question. “Why have both a Redis lock and a unique database constraint?” Cover coordination, conflict-safe claiming, worker execution, and the scope of in-memory fallback. Explain how the design responds if a process exits after claiming a file.

[Phase 1](01-startup-and-service-map.md) · Next · [Phase 3 — Graph, extraction, translation, and parsing](03-graph-extraction-and-parsing.md)
