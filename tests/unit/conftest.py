"""Unit test isolation fixtures.

Ensures unit tests run deterministically and fast without live PostgreSQL,
Redis, Qdrant, LiteLLM, MCP, or A2A services, even when a local `.env` file
is present. Environment overrides are applied at module import time so that
module-level singletons (e.g., LangGraph nodes, A2A/MCP clients) bind to
closed local ports and fail fast instead of waiting on DNS/network timeouts.
"""

import os

import pytest

from shared.config.settings import reset_settings_cache

_UNIT_TEST_ENV_DEFAULTS = {
    "APP_ENV": "development",
    "DEBUG": "false",
    "LLM_FALLBACK_ENABLED": "true",
    "REQUIRE_DURABLE_CHECKPOINTER": "false",
    "LANGFUSE_ENABLED": "false",
    "HTTP_MAX_RETRIES": "0",
    "HTTP_RETRY_BACKOFF_BASE": "0.01",
    "POSTGRES_HOST": "127.0.0.1",
    "POSTGRES_PORT": "59999",
    "POSTGRES_CONNECT_TIMEOUT": "1",
    "REDIS_HOST": "127.0.0.1",
    "REDIS_PORT": "59998",
    "REDIS_URL": "redis://127.0.0.1:59998/0",
    "QDRANT_HOST": "127.0.0.1",
    "QDRANT_PORT": "59997",
    "LITELLM_BASE_URL": "http://127.0.0.1:59996",
    "TRANSLATION_AGENT_URL": "http://127.0.0.1:59991",
    "BUSINESS_VALIDATION_AGENT_URL": "http://127.0.0.1:59992",
    "REPORTING_AGENT_URL": "http://127.0.0.1:59993",
    "DOCUMENT_MCP_URL": "http://127.0.0.1:59981",
    "TRANSLATION_MCP_URL": "http://127.0.0.1:59982",
    "VALIDATION_MCP_URL": "http://127.0.0.1:59983",
    "RAG_MCP_URL": "http://127.0.0.1:59984",
    "REPORTING_MCP_URL": "http://127.0.0.1:59985",
    "MOCK_ERP_URL": "http://127.0.0.1:59980",
}

for _key, _value in _UNIT_TEST_ENV_DEFAULTS.items():
    os.environ[_key] = _value
reset_settings_cache()


@pytest.fixture(autouse=True)
def _isolate_unit_test_environment(monkeypatch):
    """Re-apply deterministic offline/fallback settings for every unit test."""
    for key, value in _UNIT_TEST_ENV_DEFAULTS.items():
        monkeypatch.setenv(key, value)

    reset_settings_cache()
    yield
    reset_settings_cache()
