"""Unit tests for Database Persistence and Domain Boundaries."""

import uuid

try:
    import pytest
except ImportError:
    pytest = None
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository


@pytest.fixture
def repo():
    return InvoiceRepository()


def test_invoice_persistence_cycle(repo):
    inv_id = str(uuid.uuid4())
    checksum = f"chk-{inv_id}"

    # 1. Save master invoice
    repo.save_invoice({
        "invoice_id": inv_id,
        "file_checksum": checksum,
        "file_path": "/storage/incoming/inv.pdf",
        "invoice_number": "INV-TEST-900",
        "vendor_name": "Acme Supplies",
        "total_amount": 1500.0,
        "currency": "USD",
        "validation_status": "PENDING"
    })

    # Retrieve by checksum
    retrieved = repo.get_by_checksum(checksum)
    assert retrieved is not None
    assert retrieved["invoice_number"] == "INV-TEST-900"

    # 2. Save line items
    line_items = [
        {"line_number": 1, "item_code": "SKU-1001", "description": "Rack", "quantity": 6.0, "unit_price": 250.0, "line_total": 1500.0}
    ]
    repo.save_line_items(inv_id, line_items)

    # 3. Save discrepancies
    discrepancies = [
        {"field_name": "quantity", "invoice_value": "6.0", "erp_value": "4.0", "deviation_pct": 50.0, "severity": "WARNING"}
    ]
    repo.save_discrepancies(inv_id, discrepancies)

    # 4. Insert human feedback (Never overwrite original extracted value)
    fb_id = repo.save_human_feedback(
        invoice_id=inv_id,
        action="CORRECT",
        field_name="quantity",
        original_value="6.0",
        corrected_value="4.0",
        comments="Auditor confirmed 4 units received on dock."
    )
    assert fb_id is not None

    feedback_history = repo.get_human_feedback(inv_id)
    assert len(feedback_history) == 1
    assert feedback_history[0]["original_value"] == "6.0"
    assert feedback_history[0]["corrected_value"] == "4.0"

    # 5. Save report
    repo.save_report(inv_id, "JSON", '{"status": "audited"}', "/storage/reports/rep.json")
