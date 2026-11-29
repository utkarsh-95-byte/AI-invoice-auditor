"""Production-readiness tests: config validation, API security, retries, error handling, and logging."""

import json
import logging
import os
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from shared.config.settings import Settings, reset_settings_cache
from shared.exceptions import A2AError, LiteLLMError, MCPError
from shared.utils.http import HttpClient, SimpleResponse
from shared.utils.logger import StructuredJsonFormatter
from observability.tracing import (
    set_current_correlation_id,
    set_current_request_id,
    set_current_trace_id,
)


@pytest.fixture(autouse=True)
def _reset_settings():
    reset_settings_cache()
    yield
    reset_settings_cache()


# ---------------------------------------------------------------------------
# 1. Configuration & Secret Injection Validation
# ---------------------------------------------------------------------------

def test_production_config_rejects_debug_and_default_secrets(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "true")
    s = Settings()
    with pytest.raises(ValueError, match="DEBUG"):
        s.validate_startup()

    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("POSTGRES_PASSWORD", "postgres_secure_pass")
    s2 = Settings()
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        s2.validate_startup()

    monkeypatch.setenv("POSTGRES_PASSWORD", "strong_prod_pg_pass_99!")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-litellm-master-key")
    s3 = Settings()
    with pytest.raises(ValueError, match="LITELLM_MASTER_KEY"):
        s3.validate_startup()


def test_file_based_secret_injection(tmp_path, monkeypatch):
    secret_file = tmp_path / "pg_pass"
    secret_file.write_text("file_injected_secret_123\n", encoding="utf-8")
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(secret_file))
    s = Settings()
    assert s.postgres_password == "file_injected_secret_123"


def test_invalid_log_level_rejected(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "INVALID_LVL")
    s = Settings()
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        s.validate_startup()


# ---------------------------------------------------------------------------
# 2. HTTP Client Retries, Backoff, & Trace Propagation
# ---------------------------------------------------------------------------

def test_http_client_retries_on_503_and_succeeds():
    client = HttpClient(timeout=2.0, max_retries=2, backoff_base=0.01)
    responses = [
        SimpleResponse(503, "Service Unavailable"),
        SimpleResponse(200, '{"ok": true}'),
    ]
    call_count = {"n": 0}

    def fake_request(method, url, json=None, headers=None, **kwargs):
        idx = call_count["n"]
        call_count["n"] += 1
        assert "X-Trace-ID" in headers
        return responses[idx]

    with patch("shared.utils.http.HAS_HTTPX", False), \
         patch("shared.utils.http.HAS_REQUESTS", True), \
         patch("shared.utils.http.requests.request", side_effect=fake_request):
        resp = client.get("http://example.local/test")
        assert resp.status_code == 200
        assert call_count["n"] == 2


def test_http_client_does_not_retry_on_400():
    client = HttpClient(timeout=2.0, max_retries=3, backoff_base=0.01)
    call_count = {"n": 0}

    def fake_request(method, url, **kwargs):
        call_count["n"] += 1
        return SimpleResponse(400, "Bad Request")

    with patch("shared.utils.http.HAS_HTTPX", False), \
         patch("shared.utils.http.HAS_REQUESTS", True), \
         patch("shared.utils.http.requests.request", side_effect=fake_request):
        resp = client.post("http://example.local/test", json={"a": 1})
        assert resp.status_code == 400
        assert call_count["n"] == 1


# ---------------------------------------------------------------------------
# 3. LLM, MCP, & A2A Production Fail-Fast Behavior
# ---------------------------------------------------------------------------

def test_litellm_raises_when_fallback_disabled(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    from llm.client import LiteLLMGatewayClient
    client = LiteLLMGatewayClient()

    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.side_effect = ConnectionError("down")
        with pytest.raises(LiteLLMError):
            client.generate_completion("invoice-reasoning", [{"role": "user", "content": "hi"}])


def test_litellm_validates_json_response_format(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_ENABLED", "false")
    from llm.client import LiteLLMGatewayClient
    client = LiteLLMGatewayClient()

    bad_resp = SimpleResponse(200, json.dumps({"choices": [{"message": {"content": "not-json"}}]}))
    with patch("llm.client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = bad_resp
        with pytest.raises(LiteLLMError, match="Invalid JSON"):
            client.generate_completion(
                "invoice-reasoning",
                [{"role": "user", "content": "hi"}],
                response_format={"type": "json_object"},
            )


def test_mcp_and_a2a_fail_fast_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    from orchestrator.clients.mcp_client import MCPClient
    from orchestrator.clients.a2a_client import A2AClient

    mcp = MCPClient()
    a2a = A2AClient()

    with patch("orchestrator.clients.mcp_client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.side_effect = ConnectionError("down")
        with pytest.raises(MCPError):
            mcp.call_tool("document", "detect_document_type", {"file_path": "a.pdf"})

    with patch("orchestrator.clients.a2a_client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.side_effect = ConnectionError("down")
        with pytest.raises(A2AError):
            a2a.send_task("translation-agent", "t1", {"text": "hello"})


# ---------------------------------------------------------------------------
# 4. API Security, Upload Validation, Path Traversal, & Headers
# ---------------------------------------------------------------------------

def test_api_security_headers_and_auth(monkeypatch):
    import orchestrator.main as main_mod
    monkeypatch.setattr(main_mod.settings, "api_auth_key", "secret-test-key")

    client = TestClient(main_mod.app)

    # Health endpoint remains accessible without auth
    h = client.get("/health")
    assert h.status_code == 200
    assert h.headers.get("X-Content-Type-Options") == "nosniff"
    assert h.headers.get("X-Frame-Options") == "DENY"
    assert "X-Request-ID" in h.headers

    # Protected endpoint rejects missing/wrong key
    r_unauth = client.get("/invoices")
    assert r_unauth.status_code == 401

    r_ok = client.get("/invoices", headers={"X-API-Key": "secret-test-key"})
    assert r_ok.status_code == 200


def test_upload_rejects_invalid_extension_and_empty_file(monkeypatch, tmp_path):
    import orchestrator.main as main_mod
    import orchestrator.api.invoices as inv_mod
    monkeypatch.setattr(main_mod.settings, "api_auth_key", None)
    monkeypatch.setattr(inv_mod.settings, "incoming_dir", str(tmp_path))

    client = TestClient(main_mod.app)

    # Unsupported extension
    r1 = client.post("/invoices/upload", files={"file": ("malware.exe", b"MZ...", "application/octet-stream")})
    assert r1.status_code == 400

    # Empty file
    r2 = client.post("/invoices/upload", files={"file": ("empty.pdf", b"", "application/pdf")})
    assert r2.status_code == 400


def test_path_traversal_blocked_on_reports_and_invoices(monkeypatch):
    import orchestrator.main as main_mod
    monkeypatch.setattr(main_mod.settings, "api_auth_key", None)
    client = TestClient(main_mod.app)

    r1 = client.get("/reports/..;etc;passwd/json")
    assert r1.status_code == 400

    r2 = client.get("/invoices/bad$id!")
    assert r2.status_code == 400


# ---------------------------------------------------------------------------
# 5. Structured Logging & Secret Redaction
# ---------------------------------------------------------------------------

def test_structured_logger_includes_correlation_and_redacts_secrets():
    set_current_trace_id("0123456789abcdef0123456789abcdef")
    set_current_request_id("req-999")
    set_current_correlation_id("corr-888")

    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth failed with key=sk-1234567890abcdef1234567890",
        args=(),
        exc_info=None,
    )
    output = json.loads(formatter.format(record))
    assert output["trace_id"] == "0123456789abcdef0123456789abcdef"
    assert output["request_id"] == "req-999"
    assert output["correlation_id"] == "corr-888"
    assert "sk-1234567890abcdef1234567890" not in output["message"]
    assert "REDACTED" in output["message"]
