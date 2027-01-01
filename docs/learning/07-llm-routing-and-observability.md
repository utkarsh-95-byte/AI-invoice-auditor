# Phase 7 — LLM routing, failures, and tracing

Spend 50 minutes following the model call used for document parsing. Apply the same reading pattern to translation, answer generation, and evaluation. Use source reading and mocked responses for this phase.

## Follow this reading order

| Step | File and reading target | What this file contributes |
| --- | --- | --- |
| 1 | [mcp_servers/document_mcp/server.py](../../mcp_servers/document_mcp/server.py) · `parse_invoice_fields` | Provides a real caller. Find the task alias, messages, JSON response format, workflow stage, and the value the caller expects back. |
| 2 | [llm/client.py](../../llm/client.py) · `LiteLLMGatewayClient.generate_completion`, `_detect_required_capabilities`, and `_classify_failure` | Checks policy and capabilities, bounds input and output, calls the gateway, classifies failures, and returns completion text or raises an error. |
| 3 | [llm/model_registry.py](../../llm/model_registry.py) · `is_approved_alias_or_model`, `get_fallback_chain`, `alias_supports_capabilities`, and [configs/models.yaml](../../configs/models.yaml) | Describes the app-side model allowlist, eligible fallback candidates, and task capability requirements such as JSON output. |
| 4 | [litellm/config.yaml](../../litellm/config.yaml) · model groups and `litellm_settings` | Configures LiteLLM’s provider routing, retries, and fallback groups. Find the alias from step 1 in this file and compare its configured group to the app-side registry. |
| 5 | [llm/client.py](../../llm/client.py) · `LLMBudgetTracker`, `CooldownTracker`, `generate_embedding`, and `_simulate_fallback_response`; [shared/utils/http.py](../../shared/utils/http.py) · `HttpClient._request` | Shows which layer retries, what the budget counts, how cooldown affects a later call, and how local fallback and embeddings differ from chat completions. |
| 6 | [observability/tracing.py](../../observability/tracing.py), [shared/utils/logger.py](../../shared/utils/logger.py), [observability/langfuse.py](../../observability/langfuse.py), and [observability/redaction.py](../../observability/redaction.py) | Connects the IDs set by the API or worker to structured logs, outgoing headers, optional trace events, and metadata sanitization. Start from `_record_observability` in the LLM client. |
| 7 | [tests/unit/test_llm_routing_and_resilience.py](../../tests/unit/test_llm_routing_and_resilience.py) and [tests/unit/conftest.py](../../tests/unit/conftest.py) | Provides synthetic HTTP responses and offline settings to study success, rate limits, budgets, and provider errors without spending quota. |

## Trace a completion and its failure modes

1. The document parser calls `generate_completion` with `invoice-reasoning` and requests a JSON object. The app checks the allowlist when free-tier mode is enabled and checks that the alias has an eligible model for the requested capabilities.
2. The client bounds the messages and token count and posts to `/chat/completions`. LiteLLM resolves the alias according to its own configuration and can apply provider-level failover. The application’s generic HTTP client receives `max_retries=0` here. The completion method owns its app-side attempt loop and LiteLLM has separate routing behavior.
3. Successful responses are checked for non-empty text and valid JSON when requested. Auth errors, invalid requests, and safety refusals are classified as non-retryable. Quota and rate-limit responses can set a cooldown. Follow the initial cooldown check and the attempt loop separately to see when each takes effect.
4. When local fallback is enabled, eligible failure paths can use the Python simulator. The document tool also has its own regex fallback on parse errors. These behaviors are useful in development. To understand a production request, read the settings and deployment values that control fallback.

Budget counts have a scope. `LLMBudgetTracker` tracks logical calls and app-side gateway attempts for a supplied `budget_scope_id` within the process. Trace each caller to see whether it provides that ID. The parsing call in step 1 supplies a workflow stage and leaves the budget scope unset. `generate_embedding` uses its own method and can return a deterministic test vector when fallback is enabled. A mock vector exercise can confirm indexing plumbing while semantic quality requires separate evidence.

## Practice and interview check

- Read `test_primary_success_and_observability_metadata`, `test_rate_limit_cooldown_and_max_attempts`, and `test_per_workflow_budget_enforcement`. Write down the mocked response, expected call count at the application boundary, and expected behavior of the next request.
- Draw a trace timeline for an audit. Start with the middleware’s request and correlation IDs and follow the worker IDs, outgoing service headers, and LLM metadata. Explain where you would look if translation became the slowest stage.
- Interview question. “How did you protect the provider budget?” Cover task aliases, allowlist and capability checks, input limits, retry ownership, cooldowns, and cache hits. Qualify budget enforcement by call-site scope and distinguish application gateway calls from provider-side attempts.

[Phase 6](06-invoice-qa-and-rag.md) · Next · [Phase 8 — Testing, deployment, and interview rehearsal](08-testing-deployment-and-interview.md)
