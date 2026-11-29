"""Unit tests for Model Context Protocol (MCP) servers and tools."""

try:
    import pytest
except ImportError:
    pytest = None
from orchestrator.clients.mcp_client import MCPClient


@pytest.fixture
def mcp():
    return MCPClient()


def test_document_mcp_tools(mcp):
    # Test file type detection
    res = mcp.call_tool("document", "detect_document_type", {"file_path": "/path/to/invoice.pdf"})
    assert res["doc_type"] == "pdf"

    # Test regex invoice parsing
    sample_text = (
        "INVOICE #INV-9999\n"
        "Date: 2024-03-01\n"
        "PO Number: PO-2024-001\n"
        "Vendor: Acme Supplies\n"
        "Line Items:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "Total: $1000.00"
    )
    parsed = mcp.call_tool("document", "parse_invoice_fields", {"raw_text": sample_text})
    assert parsed["invoice_number"] == "INV-9999"
    assert parsed["po_number"] == "PO-2024-001"
    assert parsed["total_amount"] == 1000.0
    assert len(parsed["line_items"]) == 1
    assert parsed["line_items"][0]["item_code"] == "SKU-1001"


def test_translation_mcp_tools(mcp):
    # Spanish language detection
    res = mcp.call_tool("translation", "detect_language", {"text": "Factura número 1234 con fecha de hoy"})
    assert res["language"] == "es"

    # Translation
    trans = mcp.call_tool("translation", "translate_to_english", {
        "text": "Factura de prueba para SKU-1001",
        "source_language": "es"
    })
    assert "translated_text" in trans
    assert trans["source_language"] == "es"


def test_validation_erp_mcp_tools(mcp):
    # Field check
    inv_data = {
        "invoice_number": "INV-100",
        "invoice_date": "2024-01-01",
        "vendor_name": "Acme",
        "total_amount": 500.0,
        "currency": "USD",
        "line_items": [{"line_number": 1, "quantity": 2, "unit_price": 250.0, "line_total": 500.0}]
    }
    req_check = mcp.call_tool("validation", "check_required_fields", {"invoice_data": inv_data})
    assert req_check["is_complete"] is True

    # Total check
    tot_check = mcp.call_tool("validation", "validate_invoice_totals", {"invoice_data": inv_data})
    assert tot_check["matches"] is True
    assert tot_check["calculated_total"] == 500.0

    # PO Discrepancy comparison against PO-2024-001
    po_data = {
        "po_number": "PO-2024-001",
        "total_amount": 3800.0,
        "currency": "USD",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-1001", "quantity": 4.0, "unit_price": 250.0, "line_total": 1000.0}
        ]
    }
    # Discrepant invoice (price mismatch on line 1)
    bad_inv = {
        "total_amount": 3900.0,
        "currency": "USD",
        "line_items": [
            {"line_number": 1, "quantity": 4.0, "unit_price": 275.0, "line_total": 1100.0}
        ]
    }
    disc_res = mcp.call_tool("validation", "calculate_discrepancies", {
        "invoice_data": bad_inv,
        "po_data": po_data
    })
    assert disc_res["is_valid"] is False
    assert len(disc_res["discrepancies"]) >= 1


def test_rag_mcp_tools(mcp):
    # Document chunking
    text = "Paragraph one with invoice description.\n\nParagraph two with financial breakdown.\n\nParagraph three."
    chunks_res = mcp.call_tool("rag", "chunk_invoice_document", {
        "text": text,
        "invoice_id": "inv-test-123"
    })
    assert chunks_res["count"] == 3
    assert chunks_res["chunks"][0]["invoice_id"] == "inv-test-123"


def test_reporting_mcp_tools(mcp):
    # Formatting recommendation
    discrepancies = [{
        "field_name": "unit_price",
        "invoice_value": "275.0",
        "erp_value": "250.0",
        "severity": "CRITICAL"
    }]
    rec = mcp.call_tool("reporting", "format_recommendation", {
        "discrepancies": discrepancies,
        "missing_fields": []
    })
    # In accordance with requirements, invoices with discrepancies are forwarded to human review (never auto-rejected)
    assert rec["recommendation"] == "MANUAL_REVIEW"
    assert rec["critical_count"] == 1

    # HTML report generation
    html_res = mcp.call_tool("reporting", "generate_html_report", {
        "report_data": {
            "invoice_id": "test-id",
            "invoice_number": "INV-100",
            "discrepancies": discrepancies
        }
    })
    assert "<html>" in html_res["html_report"].lower()
    assert "INV-100" in html_res["html_report"]
