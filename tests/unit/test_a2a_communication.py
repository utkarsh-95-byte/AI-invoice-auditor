"""Unit tests for Agent-to-Agent (A2A) protocol communication."""

try:
    import pytest
except ImportError:
    pytest = None
from orchestrator.clients.a2a_client import A2AClient
from agents.translation.server import server as trans_server
from agents.business_validation.server import server as biz_server
from agents.reporting.server import server as rep_server


@pytest.fixture
def a2a():
    return A2AClient()


def test_agent_cards_publishing():
    """Verify each independent agent generates a valid A2A Agent Card."""
    # Translation Agent Card
    t_card = trans_server.card.model_dump()
    assert t_card["name"] == "translation-agent"
    assert t_card["capabilities"]["translation"] is True

    # Business Validation Agent Card
    b_card = biz_server.card.model_dump()
    assert b_card["name"] == "business-validation-agent"
    assert b_card["capabilities"]["erp_validation"] is True

    # Reporting Agent Card
    r_card = rep_server.card.model_dump()
    assert r_card["name"] == "reporting-agent"
    assert r_card["capabilities"]["reporting"] is True


def test_translation_agent_task(a2a):
    """Test dispatching task to Translation Agent via A2A."""
    result = a2a.send_task(
        agent_name="translation-agent",
        task_id="task-test-trans",
        params={"text": "Factura comercial para el pedido PO-2024-001"}
    )
    assert "translated_text" in result
    assert result["source_language"] == "es"
    assert result["confidence"] > 0.0


def test_business_validation_agent_task(a2a):
    """Test dispatching task to Business Validation Agent via A2A."""
    # Invoice matching PO-2024-001 (Valid)
    matching_invoice = {
        "invoice_number": "INV-001",
        "po_number": "PO-2024-001",
        "total_amount": 3800.0,
        "currency": "USD",
        "line_items": [
            {"line_number": 1, "item_code": "SKU-1001", "quantity": 4.0, "unit_price": 250.0, "line_total": 1000.0},
            {"line_number": 2, "item_code": "SKU-1002", "quantity": 2.0, "unit_price": 1200.0, "line_total": 2400.0},
            {"line_number": 3, "item_code": "SKU-1003", "quantity": 2.0, "unit_price": 200.0, "line_total": 400.0}
        ]
    }
    result = a2a.send_task(
        agent_name="business-validation-agent",
        task_id="task-test-bizval",
        params={"invoice_data": matching_invoice}
    )
    assert result["is_valid"] is True
    assert len(result["discrepancies"]) == 0


def test_business_validation_agent_discrepancy(a2a):
    """Test Business Validation Agent detecting price discrepancy."""
    mismatched_invoice = {
        "invoice_number": "INV-002",
        "po_number": "PO-2024-001",
        "total_amount": 4200.0,
        "currency": "USD",
        "line_items": [
            {"line_number": 1, "item_code": "SKU-1001", "quantity": 4.0, "unit_price": 350.0, "line_total": 1400.0}
        ]
    }
    result = a2a.send_task(
        agent_name="business-validation-agent",
        task_id="task-test-bizval-disc",
        params={"invoice_data": mismatched_invoice}
    )
    assert result["is_valid"] is False
    assert len(result["discrepancies"]) >= 1


def test_reporting_agent_task(a2a):
    """Test dispatching task to Reporting Agent via A2A."""
    report_data = {
        "invoice_id": "inv-rep-1",
        "invoice_number": "INV-REP-001",
        "vendor_name": "Acme Industrial Supplies",
        "po_number": "PO-2024-001",
        "total_amount": 3800.0,
        "currency": "USD",
        "discrepancies": [],
        "missing_fields": []
    }
    result = a2a.send_task(
        agent_name="reporting-agent",
        task_id="task-test-report",
        params={"report_data": report_data}
    )
    assert result["recommendation"] == "APPROVE"
    assert "html_report" in result
    assert "json_report" in result
