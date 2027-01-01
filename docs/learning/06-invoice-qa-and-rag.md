# Phase 6 — Invoice Q&A and retrieval-augmented generation

Spend 65 minutes on the question-answering feature. There are two code paths to follow. Indexing prepares invoices for search, and the query graph decides how to answer a particular question.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [orchestrator/graph/nodes.py](../../orchestrator/graph/nodes.py) · find calls to `index_invoice`, then [orchestrator/graph/rag_graph/indexing.py](../../orchestrator/graph/rag_graph/indexing.py) · `index_invoice` and `recover_index_from_postgres` | Shows how invoice data becomes index text. The agent combines record fields, discrepancies, lines, raw text, and available report text, then chunks, embeds, and upserts it to Qdrant. Recovery builds from repository records. |
| 2 | [streamlit_ui/pages/5_Ask_Questions.py](../../streamlit_ui/pages/5_Ask_Questions.py), [streamlit_ui/api_client.py](../../streamlit_ui/api_client.py) · `ask_question`, and [orchestrator/api/rag.py](../../orchestrator/api/rag.py) · `ask_question` | Sends the question and optional invoice ID to `POST /query`. The handler invokes the query graph and exposes the answer, routing, retrieved chunks, and other metadata through [shared/schemas/rag.py](../../shared/schemas/rag.py). |
| 3 | [orchestrator/graph/rag_graph/graph.py](../../orchestrator/graph/rag_graph/graph.py) · `build_query_rag_graph`, `classify_and_guard_node`, `sql_query_node`, and [orchestrator/graph/state.py](../../orchestrator/graph/state.py) · `QueryGraphState` | Shows the short circuit for blocked input, the structured route, and the retrieval route. Draw the edges before following the agent-like helpers. |
| 4 | [llm/client.py](../../llm/client.py) · `synthesize_rag_answer` and [orchestrator/graph/rag_graph/augmentation.py](../../orchestrator/graph/rag_graph/augmentation.py) · `augment_context` | Builds context from repository invoice data and discrepancies. Structured questions try deterministic synthesis first. Retrieval questions can add reranked and sanitized chunks. |
| 5 | [cache/rag_cache.py](../../cache/rag_cache.py) · `_build_key`, `get_cached_answer`, `cache_answer` | Caches RAG answers by normalized question, invoice scope, model alias, and prompt and rules versions. It validates cached output again at read time. |
| 6 | [orchestrator/graph/rag_graph/retrieval.py](../../orchestrator/graph/rag_graph/retrieval.py) · `retrieve`, and [mcp_servers/rag_mcp/server.py](../../mcp_servers/rag_mcp/server.py) · `chunk_invoice_document`, `retrieve_semantic_chunks`, `rerank_chunks` | Shows the query embedding, vector lookup or local fallback, invoice filtering, and reranking. Read the MCP query parameters and retrieval agent together to locate the scope check. |
| 7 | [orchestrator/graph/rag_graph/generation.py](../../orchestrator/graph/rag_graph/generation.py) · `generate_answer` and [orchestrator/graph/rag_graph/reflection.py](../../orchestrator/graph/rag_graph/reflection.py) · `evaluate` | Prompts generation to ground its answer in supplied context, then evaluates context relevance, groundedness, and answer relevance. Reflection can use a heuristic score when evaluation JSON cannot be parsed. |
| 8 | [guardrails/guardrail_service.py](../../guardrails/guardrail_service.py) and [configs/guardrails.yaml](../../configs/guardrails.yaml) | Helps you locate input checks, retrieved-text sanitization, and output validation. Follow the calls from `classify_and_guard_node`, `augment_context`, `reflect_node`, and the cache. |

## Trace two questions

- **Structured question.** “How many invoices are there?” enters the keyword classifier, goes to `sql_query_node`, and builds repository-backed context through `augment_context`. It tries a deterministic answer using `synthesize_rag_answer` and falls back to generation if the helper signals insufficient context. Read the node body to see where the data comes from. The method name `sql_query_node` describes the structured route.
- **RAG question.** “Why did invoice DEMO-01 require review?” routes to the RAG cache. On a miss, the graph retrieves chunks, builds context, generates, and reflects. Reflection validates the output and can cache a passing answer. `retry_decision` can send the flow back to retrieval while within its retry bound.

The database and index serve different reads. The index represents text assembled at indexing time. `augment_context` also reads current records. Trace the optional `invoice_id` through retrieval and the cache key, then check how `augment_context` loads records. Invoice filtering of retrieved chunks alone cannot establish the scope of every fact in the assembled context.

## Practice and interview check

1. Sketch the RAG path for a cache hit and a cache miss. Mark every point where an input, retrieved chunk, or output is checked.
2. With a mocked failing reflection score, follow `current_retry` in `reflect_node` and the incremented counter in `retry_decision`. Identify the branch that ends the loop and inspect what answer it actually returns.
3. Read [test_query_and_rag.py](../../tests/unit/test_query_and_rag.py) · `test_structured_query_routing`, `test_rag_open_ended_question`, and `test_guardrail_blocks_unsafe_query`. Identify the seeded data and what each assertion demonstrates.
4. Interview question. “How does the assistant ground an answer?” Walk through embedding search, retrieved evidence and current records, generation instructions, and reflection. Describe one failure case you would test with fixtures.

[Phase 5](05-human-review-and-reports.md) · Next · [Phase 7 — LLM routing, failures, and tracing](07-llm-routing-and-observability.md)
