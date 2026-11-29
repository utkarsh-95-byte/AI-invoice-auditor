"""Additional deterministic unit tests covering Mock ERP, redaction, and structured LLM outputs."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from llm.client import LiteLLMGatewayClient
from mock_erp.main import app as mock_erp_app
from observability.redaction import redact_sensitive_info, sanitize_trace_metadata
from shared.utils.http import SimpleResponse

pytestmark = pytest.mark.unit


def test_mock_erp_health_and_not_found():
    """Verify Mock ERP health endpoint and 404 handling for missing records."""
    with (
        patch("mock_erp.main.sync_all_erp_data"),
        patch("mock_erp.main.get_purchase_order_by_number", return_value=None),
        patch("mock_erp.main.get_vendor_by_id", return_value=None),
        patch("mock_erp.main.get_sku_by_code", return_value=None),
    ):
        client = TestClient(mock_erp_app)

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"

        assert client.get("/po/PO-DOES-NOT-EXIST").status_code == 404
        assert client.get("/vendor/V-MISSING").status_code == 404
        assert client.get("/sku/SKU-MISSING").status_code == 404


def test_mock_erp_po_lookup_returns_record():
    """Verify Mock ERP returns a valid PO payload when found."""
    sample_po = {
        "po_number": "PO-2024-001",
        "vendor_id": "V-001",
        "order_date": "2024-01-10",
        "total_amount": 3800.0,
        "currency": "USD",
        "status": "OPEN",
        "line_items": [
            {
                "line_number": 1,
                "sku_code": "SKU-1001",
                "description": "Heavy Duty Pallet Rack",
                "quantity": 4.0,
                "unit_price": 250.0,
                "line_total": 1000.0,
            }
        ],
    }
    with (
        patch("mock_erp.main.sync_all_erp_data"),
        patch("mock_erp.main.get_purchase_order_by_number", return_value=sample_po),
    ):
        client = TestClient(mock_erp_app)
        resp = client.get("/po/PO-2024-001")
        assert resp.status_code == 200
        body = resp.json()
        assert body["po_number"] == "PO-2024-001"
        assert body["total_amount"] == 3800.0
        assert len(body["line_items"]) == 1


def test_redaction_masks_api_keys_and_metadata():
    """Verify secret patterns and trace metadata keys are redacted."""
    raw = "Auth failed with sk-abcdefghijklmnop1234 and AKIAIOSFODNN7EXAMPLE password=supersecret"
    masked = redact_sensitive_info(raw)
    assert "sk-abcdefghijklmnop1234" not in masked
    assert "AKIAIOSFODNN7EXAMPLE" not in masked
    assert "supersecret" not in masked
    assert "sk-***REDACTED***" in masked
    assert "AKIA***REDACTED***" in masked

    meta = sanitize_trace_metadata(
        {
            "master_key": "sk-1234567890abcdef1234",
            "note": "Using key=mysecretvalue123",
            "invoice_id": "INV-001",
        }
    )
    assert meta["master_key"] == "***REDACTED***"
    assert "mysecretvalue123" not in meta["note"]
    assert meta["invoice_id"] == "INV-001"


def test_litellm_structured_json_completion_with_mock():
    """Verify LiteLLMClient parses mocked OpenAI-style structured JSON responses without network calls."""
    fake_payload = {"choices": [{"message": {"content": '{"invoice_number": "INV-100", "total_amount": 3800.0}'}}]}
    import json

    mock_resp = SimpleResponse(200, json.dumps(fake_payload))

    with patch("llm.client.HttpClient.post", return_value=mock_resp):
        client = LiteLLMGatewayClient()
        result = client.generate_completion(
            model_alias="invoice-reasoning",
            messages=[{"role": "user", "content": "Extract invoice JSON"}],
            response_format={"type": "json_object"},
        )
        parsed = json.loads(result)
        assert parsed["invoice_number"] == "INV-100"
        assert parsed["total_amount"] == 3800.0
