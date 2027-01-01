# Phase 5 — Human review, persistence, and reports

Spend 60 minutes on this phase. Start with the invoice from Phase 4, where the PO had a unit price of 100 and the invoice reported 106. Trace its first review round and a corrected submission.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [orchestrator/graph/main_graph.py](../../orchestrator/graph/main_graph.py) · edges around `human_review`, and [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `recommendation_node`, `human_review_node` | Saves the initial audit and review data, then calls LangGraph’s `interrupt` with fields, discrepancies, and review count. The graph can pause while the HTTP app continues handling requests. |
| 2 | [orchestrator/persistence/checkpointer.py](../../orchestrator/persistence/checkpointer.py) · `get_checkpointer` | Chooses PostgreSQL-backed graph checkpoints or an in-memory saver when permitted. A resume call targets the same `configurable.thread_id`. |
| 3 | [streamlit_ui/pages/3_Invoice_Review.py](../../streamlit_ui/pages/3_Invoice_Review.py) · the review form and action buttons, then [streamlit_ui/api_client.py](../../streamlit_ui/api_client.py) · `get_pending_reviews`, `submit_feedback` | Displays pending and historical invoice information and sends an action with field corrections, comments, and the auditor label. |
| 4 | [orchestrator/api/feedback.py](../../orchestrator/api/feedback.py) · `FeedbackSubmission`, `get_pending_reviews`, `submit_human_feedback` | Defines the action payloads, checks invoice existence and in-flight status, and coordinates approval, rejection, or revalidation. |
| 5 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · `revalidate_node`, `report_node`, `indexing_node` | Applies corrections, records feedback, updates discrepancies and review count, writes report artifacts, and triggers indexing through the graph. |
| 6 | [orchestrator/persistence/repositories/invoice_repository.py](../../orchestrator/persistence/repositories/invoice_repository.py) · `save_invoice`, `save_human_feedback`, `save_report`, `get_invoice`, `list_pending_reviews`; [003_audit_tables.sql](../../database/init/003_audit_tables.sql) | Connects methods to the master invoice, line item, discrepancy, feedback, and report tables. See how `invoice_id` joins those records. |
| 7 | [orchestrator/api/reports.py](../../orchestrator/api/reports.py) · `get_json_report`, `get_html_report`, and [streamlit_ui/pages/4_Audit_Reports.py](../../streamlit_ui/pages/4_Audit_Reports.py) | The API checks saved report files and PostgreSQL content against the current recommendation and can regenerate from the invoice record. The UI previews HTML and offers report downloads. |

## Trace each review action

| Action | What the feedback endpoint does | Expected decision from this branch |
| --- | --- | --- |
| `APPROVE` | Records approval and optional edits, clears discrepancies, saves the approved record, and writes the report. It then attempts a checkpoint resume and re-index. | `APPROVE` and a `COMPLETED` response. |
| `REJECT` | Records rejection, saves the rejected record, writes the report, then attempts a checkpoint resume and re-index. | `REJECT` and a `REJECTED` response. |
| `REVALIDATE` or `CORRECT` | Requires non-empty core fields. The endpoint constructs state from the invoice record and calls `revalidate_node` and `report_node` directly. Revalidation records corrections, increments the round, and reruns business validation against ERP. | Zero remaining discrepancies leads to approval. Remaining discrepancies lead to `MANUAL_REVIEW` and `AWAITING_REVIEW` again. |

The review form uses stored invoice and discrepancy data. The checkpoint holds the graph’s resumable state. Follow `invoice_id` to the stored record and follow `thread_id` to the graph. Treat the route response, graph return, and persisted fields as separate observations when you trace an action.

For example, on the automatic approval branch `recommendation_node` returns `RECOMMENDED` as its processing status. In `report_node`, the save uses the incoming processing status and the node then returns `COMPLETED`. The approval workflow test asserts the returned graph state. To establish what polling sees, follow `get_invoice_status` through the repository and check the stored value independently.

## Practice and interview check

1. On paper, fix the price and invoice total from Phase 4, then submit `REVALIDATE`. Write the effective fields, next review count, remaining discrepancies, and expected recommendation. Repeat with a remaining discrepancy.
2. Read [test_human_review_and_revalidation.py](../../tests/unit/test_human_review_and_revalidation.py). Start with `test_human_review_pause_and_resume`, then read `test_human_review_direct_approval` and `test_human_review_direct_rejection`. All three call the graph directly. For HTTP response assertions, open [test_async_dedup_and_resilience.py](../../tests/unit/test_async_dedup_and_resilience.py) and find `test_feedback_blocked_while_in_flight_and_allowed_after_hitl_pause`.
3. Interview question. “How can a workflow wait for a human across requests?” Explain the interrupt, checkpoint backend, same thread ID, and the record the UI reads. Then explain how this repo’s direct revalidation path differs from the checkpoint resume path.
4. Interview question. “How can an auditor see what changed?” Trace the recorded feedback fields, updated invoice values, and the report endpoint’s recommendation checks.

[Phase 4](04-validation-erp-and-recommendations.md) · Next · [Phase 6 — Invoice Q&A and RAG](06-invoice-qa-and-rag.md)
