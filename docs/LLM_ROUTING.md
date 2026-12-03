# LLM Routing, Multi-Provider Fallback, and Zero-Cost Policy

This document describes the Phase 3.5 LLM reliability, capability-aware multi-provider routing, zero-cost enforcement, and observability architecture for the AI Invoice Auditor.

## 1. Provider and Model Configuration

All LLM calls from the orchestrator, LangGraph subgraphs, MCP servers, and A2A agents are routed through the centralized **LiteLLM Gateway** (`litellm/config.yaml`). Direct provider SDK calls from application code are avoided.

### Supported Providers

| Tier | Provider | Environment Variable | Required? | Billing / Free-Tier Requirement |
|---|---|---|---|---|
| **Primary** | Google Gemini (AI Studio) | `GEMINI_API_KEY` | Yes | Google AI Studio Free Tier (no Cloud Billing account linked) |
| **Secondary** | GroqCloud | `GROQ_API_KEY` | Optional | Groq Free Plan (~30 RPM / 1,000 RPD) |
| **Tertiary** | OpenRouter | `OPENROUTER_API_KEY` | Optional | Free `:free` and `openrouter/free` models only (`$0/token`, no paid fallback) |

If `GROQ_API_KEY` or `OPENROUTER_API_KEY` is omitted, LiteLLM Proxy automatically sets `ignore_invalid_deployments=True` internally when initializing the Router so it starts cleanly and skips unconfigured deployments without repeated authentication errors (do not set `ignore_invalid_deployments` under `router_settings` in `litellm/config.yaml`, as LiteLLM Proxy manages it outside config and logs a warning if duplicated).

## 2. Selected Models & Capability Matrix

| Provider | Exact Model ID (LiteLLM) | Capabilities | Free-Tier Status |
|---|---|---|---|
| Gemini | `gemini/gemini-3.6-flash` | Text, Reasoning, Structured Output, Tool Calling, Translation, Vision | Free Tier |
| Gemini | `gemini/gemini-flash-latest` | Text, Reasoning, Structured Output, Tool Calling, Translation, Vision | Free Tier |
| Gemini | `gemini/gemini-flash-lite-latest` | Text, Structured Output, Tool Calling, Translation | Free Tier |
| Gemini | `gemini/gemini-embedding-001` | Embeddings (`1536` dimensions — Qdrant compatible) | Free Tier |
| Groq | `groq/openai/gpt-oss-120b` | Text, Reasoning, Structured Output, Tool Calling, Translation | Free Plan |
| Groq | `groq/openai/gpt-oss-20b` | Text, Structured Output, Tool Calling, Translation | Free Plan |
| Groq | `groq/qwen/qwen3.8-27b` | Text, Reasoning, Structured Output, Tool Calling, Translation, Vision | Free Plan |
| OpenRouter | `openrouter/openrouter/free` | Auto-router over free models (filters for tools, structured outputs, vision) | `$0/token` |
| OpenRouter | `openrouter/nvidia/nemotron-3.5-super-vl:free` | Text, Reasoning, Structured Output, Tool Calling, Vision | `$0/token` |
| OpenRouter | `openrouter/google/gemma-4-31b-it:free` | Text, Reasoning, Structured Output, Tool Calling, Translation, Vision | `$0/token` |

> **Embedding Compatibility:** `invoice-embedding` remains pinned to `gemini/gemini-embedding-001` (`dimensions: 1536`) to preserve Qdrant vector index compatibility.

## 3. Capability-Aware Routing & Fallback Order

| Application Alias | Primary (Gemini) | Secondary (Groq) | Tertiary (OpenRouter Free) |
|---|---|---|---|
| `invoice-reasoning` | `gemini-3.6-flash`, `gemini-flash-latest` | `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` | `openrouter/free`, `nvidia/nemotron-3.5-super-vl:free` |
| `invoice-translation` | `gemini-flash-lite-latest`, `gemini-3.6-flash` | `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` | `google/gemma-4-31b-it:free`, `openrouter/free` |
| `rag-generation` | `gemini-3.6-flash`, `gemini-flash-latest` | `openai/gpt-oss-120b`, `openai/gpt-oss-20b` | `openrouter/free`, `google/gemma-4-31b-it:free` |
| `rag-evaluation` | `gemini-flash-lite-latest`, `gemini-3.6-flash` | `openai/gpt-oss-20b`, `openai/gpt-oss-120b` | `nvidia/nemotron-3.5-super-vl:free`, `openrouter/free` |
| `invoice-tool-calling` | `gemini-3.6-flash`, `gemini-flash-latest` | `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` | `openrouter/free`, `nvidia/nemotron-3.5-super-vl:free` |
| `invoice-vision` | `gemini-3.6-flash`, `gemini-flash-latest` | `qwen/qwen3.8-27b` | `nvidia/nemotron-3.5-super-vl:free`, `google/gemma-4-31b-it:free` |

**Capability Enforcement:** `fallback_on_unsupported_params: false` in `litellm/config.yaml` and capability checks in `llm/client.py` + `llm/model_registry.py` ensure tools, `response_format` schemas, and `image_url` inputs are never silently discarded.

## 4. Rate Limits, Retries & Cooldowns

- **Bounded Upstream Attempts:** `LLM_MAX_UPSTREAM_ATTEMPTS=3` (default) with exponential backoff + jitter. `HttpClient` uses `max_retries=0` for LiteLLM calls to prevent retry amplification.
- **Failure Classification & Cooldowns:**
  - Temporary `429` rate limit: respects `Retry-After` header, minimum `LLM_COOLDOWN_RATE_LIMIT_SECONDS=60`.
  - Daily quota / credit exhaustion: `LLM_COOLDOWN_QUOTA_EXHAUSTED_SECONDS=3600`.
  - HTTP `5xx` / timeout / connection error: `LLM_COOLDOWN_PROVIDER_ERROR_SECONDS=120`.
  - **Non-retryable:** `401`/`403` auth errors, `400`/`422` invalid requests, and provider **safety/content-policy refusals** fail fast and are never retried or bypassed.

## 5. Zero-Cost Safeguards

- `LLM_FREE_TIER_ONLY=true` enforces the `approved_free_models` allowlist in `configs/models.yaml`.
- Per-workflow / per-invoice budgets: `LLM_MAX_CALLS_PER_INVOICE=6`, `LLM_MAX_CALLS_PER_WORKFLOW=8`.
- Input & output bounds: `LLM_MAX_INPUT_CHARS=16000`, `LLM_MAX_TOKENS_PER_CALL=2048`.
- Deterministic SQL/business-rule synthesis runs before LLM generation in `sql_query_node`, and Redis caches (`TranslationCache`, `RAGCache`) include model and prompt/rule versions in cache keys while never caching transient errors.

## 6. Observability

Every completion logs structured metadata (and forwards to LangFuse when enabled) without exposing API keys or raw invoice contents:
`requested_alias`, `actual_model`, `provider`, `workflow_stage`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency_ms`, `attempt_count`, `logical_request_id`, `fallback_reason`, `rate_limit_event`, `cache_hit`, `estimated_cost_usd`.

## 7. Testing Strategy

- **CI & Local Unit Tests (Zero Live Calls):** Run `pytest tests/unit -q`. All provider responses, rate limits, cooldowns, and failovers are mocked.
- **Manual Opt-In Smoke Test:** Only run manually when verifying real provider connectivity:
  ```powershell
  RUN_LIVE_LLM_TESTS=true pytest tests/live/test_live_llm.py -v
  ```

## 8. Adding/Removing Models & Troubleshooting

1. Add or remove the model under `approved_free_models` and `aliases.<alias>.fallback_chain` in `configs/models.yaml`.
2. Add or remove the corresponding deployment in `litellm/config.yaml` and update `router_settings.fallbacks`.
3. **Troubleshooting Quota Exhaustion:** Check `docker logs litellm` and `docker logs agent-orchestrator` for `rate_limit` or `quota_exhausted` events. Configure `GROQ_API_KEY` and/or `OPENROUTER_API_KEY` in `.env` to enable automatic secondary/tertiary failover.

## 9. Free-Tier Limitations & Data Privacy

- Free-tier providers impose strict RPM/RPD/TPD ceilings and may queue or rate-limit burst traffic.
- **Data Privacy:** On Google AI Studio Free Tier, Groq Free Plan, and OpenRouter free community endpoints, providers may log or use prompts per their free-tier terms. Avoid sending sensitive production PII/invoices to free-tier endpoints without reviewing each provider's data-usage policy.
