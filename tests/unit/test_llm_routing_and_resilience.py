"""Mocked unit tests for multi-provider LLM routing, capability checks, cooldowns, budgets, caching, and checkpointer."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from cache.rag_cache import RAGCache
from cache.translation_cache import TranslationCache
from llm.client import (
    LiteLLMGatewayClient,
    get_budget_tracker,
    get_cooldown_tracker,
)
from llm.model_registry import ModelRegistry
from shared.config.settings import reset_settings_cache
from shared.exceptions import LiteLLMError
from shared.utils.http import SimpleResponse


@pytest.fixture(autouse=True)
def _clean_llm_state():
    get_cooldown_tracker().clear()
    get_budget_tracker().reset()
    reset_settings_cache()
    yield
    get_cooldown_tracker().clear()
    get_budget_tracker().reset()
    reset_settings_cache()


def test_litellm_config_routing_groups_and_fallback_order():
    """Verify litellm/config.yaml defines Gemini -> Groq -> OpenRouter fallbacks without paid models."""
    cfg = yaml.safe_load(Path("litellm/config.yaml").read_text(encoding="utf-8"))
    models_by_name = {}
    for entry in cfg["model_list"]:
        models_by_name.setdefault(entry["model_name"], []).append(entry["litellm_params"]["model"])

    # Primary groups use Gemini
    assert all(m.startswith("gemini/") for m in models_by_name["invoice-reasoning"])
    assert all(m.startswith("gemini/") for m in models_by_name["invoice-translation"])
    assert all(m.startswith("gemini/") for m in models_by_name["rag-generation"])
    assert all(m.startswith("gemini/") for m in models_by_name["rag-evaluation"])
    assert all(m.startswith("gemini/") for m in models_by_name["invoice-tool-calling"])
    assert all(m.startswith("gemini/") for m in models_by_name["invoice-vision"])
    # Embedding unchanged for Qdrant 1536-dim compatibility
    assert models_by_name["invoice-embedding"] == ["gemini/gemini-embedding-001"]

    # Vision group must exclude text-only Groq models
    assert "groq/openai/gpt-oss-120b" not in models_by_name["invoice-vision-groq"]
    assert "groq/qwen/qwen3.8-27b" in models_by_name["invoice-vision-groq"]

    # OpenRouter models must all be explicitly free variants
    for name, mlist in models_by_name.items():
        if name.endswith("-openrouter"):
            for m in mlist:
                assert m == "openrouter/openrouter/free" or m.endswith(":free"), f"Non-free OpenRouter model: {m}"

    # Fallback order: Gemini -> Groq -> OpenRouter
    fallbacks = {}
    for fb in cfg["router_settings"]["fallbacks"]:
        fallbacks.update(fb)
    assert fallbacks["invoice-reasoning"] == ["invoice-reasoning-groq", "invoice-reasoning-openrouter"]
    assert fallbacks["invoice-vision"] == ["invoice-vision-groq", "invoice-vision-openrouter"]
    assert "ignore_invalid_deployments" not in cfg["router_settings"]
    assert cfg["router_settings"]["fallback_on_unsupported_params"] is False
    assert cfg["litellm_settings"]["turn_off_message_logging"] is True
    assert cfg["general_settings"]["disable_spend_logs"] is True
    assert cfg["general_settings"]["store_prompts_in_spend_logs"] is False
    assert cfg["general_settings"]["disable_model_info_refresh"] is True


def test_capability_aware_fallback_chains():
    reg = ModelRegistry()
    vision_chain = reg.get_fallback_chain("invoice-vision")
    assert "gemini/gemini-3.6-flash" in vision_chain
    assert "groq/qwen/qwen3.8-27b" in vision_chain
    assert "openrouter/nvidia/nemotron-3.5-super-vl:free" in vision_chain
    assert "groq/openai/gpt-oss-120b" not in vision_chain

    # Requesting vision on a text-only model must be rejected
    assert reg.alias_supports_capabilities("groq/openai/gpt-oss-120b", {"vision"}) is False


def test_paid_model_blocked_by_free_tier_policy(monkeypatch):
    monkeypatch.setenv("LLM_FREE_TIER_ONLY", "true")
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    client = LiteLLMGatewayClient()
    with pytest.raises(LiteLLMError, match="free-tier-only policy"):
        client.generate_completion("openai/gpt-4o", [{"role": "user", "content": "hi"}])


def test_capability_mismatch_never_drops_tools_or_images(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    client = LiteLLMGatewayClient()
    vision_msgs = [
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}}]}
    ]
    with pytest.raises(LiteLLMError, match="does not support required capabilities"):
        client.generate_completion("groq/openai/gpt-oss-120b", vision_msgs)


def test_primary_success_and_observability_metadata(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    client = LiteLLMGatewayClient()
    ok_resp = SimpleResponse(
        200,
        json.dumps({
            "model": "gemini/gemini-3.6-flash",
            "choices": [{"message": {"content": "Audit passed"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
        }),
    )
    with patch("llm.client.HttpClient") as mock_http, \
         patch.object(client.tracker, "trace_event") as mock_trace:
        mock_http.return_value.__enter__.return_value.post.return_value = ok_resp
        out = client.generate_completion(
            "invoice-reasoning",
            [{"role": "user", "content": "Check invoice"}],
            workflow_stage="validation",
        )
        assert out == "Audit passed"
        mock_trace.assert_called_once()
        event_name, meta = mock_trace.call_args[0]
        assert event_name == "litellm_completion"
        assert meta["requested_alias"] == "invoice-reasoning"
        assert meta["actual_model"] == "gemini/gemini-3.6-flash"
        assert meta["provider"] == "gemini"
        assert meta["workflow_stage"] == "validation"
        assert meta["total_tokens"] == 17
        assert meta["attempt_count"] == 1
        assert meta["estimated_cost_usd"] == 0.0


def test_rate_limit_cooldown_and_max_attempts(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("LLM_MAX_UPSTREAM_ATTEMPTS", "3")
    monkeypatch.setenv("HTTP_RETRY_BACKOFF_BASE", "0.001")
    client = LiteLLMGatewayClient()

    rate_resp = SimpleResponse(429, "Rate limit exceeded")
    call_count = {"n": 0}

    def fake_post(*args, **kwargs):
        call_count["n"] += 1
        return rate_resp

    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.side_effect = fake_post
        with pytest.raises(LiteLLMError, match="All eligible LLM providers unavailable"):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])

    assert call_count["n"] == 3
    assert client.cooldowns.is_in_cooldown("invoice-reasoning")
    assert client.cooldowns.get_reason("invoice-reasoning") == "rate_limit"

    # Subsequent call during cooldown fails fast without calling upstream
    with patch("llm.client.HttpClient") as mock_http2:
        with pytest.raises(LiteLLMError, match="temporarily in cooldown"):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])
        mock_http2.assert_not_called()


def test_quota_exhaustion_and_non_retryable_errors(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("HTTP_RETRY_BACKOFF_BASE", "0.001")
    client = LiteLLMGatewayClient()

    # Auth error must fail fast in 1 attempt
    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = SimpleResponse(401, "Invalid API key")
        with pytest.raises(LiteLLMError, match="auth_error"):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])
        assert mock_http.return_value.__enter__.return_value.post.call_count == 1

    # Safety refusal must NOT be retried or overridden
    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = SimpleResponse(400, "Blocked by safety policy")
        with pytest.raises(LiteLLMError, match="safety_refusal"):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])
        assert mock_http.return_value.__enter__.return_value.post.call_count == 1

    # Daily quota exhaustion triggers long cooldown
    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = SimpleResponse(429, "Daily quota exhausted")
        with pytest.raises(LiteLLMError):
            client.generate_completion("rag-generation", [{"role": "user", "content": "hi"}])
        assert client.cooldowns.get_reason("rag-generation") == "quota_exhausted"


def test_5xx_retry_then_succeeds(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("HTTP_RETRY_BACKOFF_BASE", "0.001")
    client = LiteLLMGatewayClient()

    responses = [
        SimpleResponse(503, "Service Unavailable"),
        SimpleResponse(200, json.dumps({"model": "groq/openai/gpt-oss-120b", "choices": [{"message": {"content": "Recovered"}}], "usage": {"total_tokens": 9}})),
    ]
    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.side_effect = responses
        out = client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])
        assert out == "Recovered"


def test_per_workflow_budget_enforcement(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("LLM_MAX_CALLS_PER_WORKFLOW", "2")
    client = LiteLLMGatewayClient()
    ok_resp = SimpleResponse(200, json.dumps({"choices": [{"message": {"content": "ok"}}]}))

    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = ok_resp
        client.generate_completion("invoice-reasoning", [{"role": "user", "content": "1"}], budget_scope_id="inv-100")
        client.generate_completion("invoice-reasoning", [{"role": "user", "content": "2"}], budget_scope_id="inv-100")
        with pytest.raises(LiteLLMError, match="budget exceeded"):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "3"}], budget_scope_id="inv-100")


def test_cache_keys_include_model_and_versions():
    t_cache = TranslationCache()
    k1 = t_cache._build_key("Rechnung 1", target_lang="en", model="invoice-translation", prompt_version="v1")
    k2 = t_cache._build_key("Rechnung 1", target_lang="en", model="invoice-translation", prompt_version="v2")
    assert k1 != k2

    r_cache = RAGCache()
    rk1 = r_cache._build_key("How many invoices?", invoice_id="all", prompt_version="v1", rules_version="v1")
    rk2 = r_cache._build_key("How many invoices?", invoice_id="all", prompt_version="v1", rules_version="v2")
    assert rk1 != rk2


def test_sql_query_node_uses_deterministic_synthesis_without_llm():
    from orchestrator.graph.rag_graph.graph import augmentation_agent, generation_agent, sql_query_node

    fake_ctx = "Invoice INV-1 | Vendor: Acme | PO: PO-1 | Total: USD 100.0 | Status: COMPLETED | Recommendation: APPROVE (Round #1) | Discrepancies: None"
    with patch.object(augmentation_agent, "augment_context", return_value=fake_ctx), \
         patch.object(generation_agent, "generate_answer") as mock_gen:
        res = sql_query_node({"question": "How many invoices are there?"})
        assert "1 total" in res["final_response"]
        mock_gen.assert_not_called()


def test_durable_checkpointer_required_in_production(monkeypatch):
    from orchestrator.persistence.checkpointer import get_checkpointer

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    monkeypatch.setenv("REQUIRE_DURABLE_CHECKPOINTER", "true")
    reset_settings_cache()

    with pytest.raises(RuntimeError, match="Durable PostgreSQL checkpointer is required"):
        get_checkpointer()


def test_api_client_forwards_api_key_header():
    from streamlit_ui.api_client import OrchestratorAPIClient

    client = OrchestratorAPIClient(base_url="http://localhost:8000", api_key="test-secret-123")
    assert client.headers["X-API-Key"] == "test-secret-123"
