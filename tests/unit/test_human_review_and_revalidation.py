"""Unit tests for Human-in-the-Loop review, feedback submission, and revalidation."""

import os
import tempfile

try:
    import pytest
except ImportError:
    pytest = None
from langgraph.types import Command

from orchestrator.graph.main_graph import invoice_graph
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository


@pytest.fixture
def repo():
    return InvoiceRepository()


@pytest.fixture
def discrepant_invoice_file():
    """Create a temporary invoice with price discrepancy triggering MANUAL_REVIEW."""
    import uuid
    uid = uuid.uuid4().hex[:8]
    content = (
        f"INVOICE NUMBER: INV-DISC-{uid}\n"
        "DATE: 2024-01-15\n"
        "VENDOR: Acme Industrial Supplies\n"
        "PURCHASE ORDER: PO-2024-001\n"
        "LINE ITEMS:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "SKU-1002 Industrial Forklift Battery 2.0 1200.00 2400.00\n"
        "SKU-1003 Hydraulic Jack 5-Ton 2.0 205.00 410.00\n"  # PO has 200.00, Invoice has 205.00
        "TOTAL AMOUNT: $3810.00\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".pdf", delete=False) as f:
        f.write(content)
        path = f.name
    yield path
    if os.path.exists(path):
        os.remove(path)


def test_human_review_pause_and_resume(discrepant_invoice_file, repo):
    """
    Test workflow pauses for review on discrepancy, accepts human correction,
    preserves original extracted values, resumes from checkpoint, and revalidates.
    """
    import uuid
    uid = uuid.uuid4().hex[:8]
    thread_id = f"test-thread-hil-review-{uid}"
    invoice_id = f"inv-hil-test-001-{uid}"
    initial_state = {
        "invoice_id": invoice_id,
        "file_path": discrepant_invoice_file,
        "thread_id": thread_id
    }
    config = {"configurable": {"thread_id": thread_id}}

    # 1. Run workflow -> It pauses at human_review interrupt
    state_after_pause = invoice_graph.invoke(initial_state, config=config)

    # Verify pause condition
    assert state_after_pause.get("recommendation") == "MANUAL_REVIEW"
    assert state_after_pause.get("requires_human_review") is True
    assert len(state_after_pause.get("discrepancies", [])) >= 1

    # Original extracted data is captured
    orig_total = state_after_pause.get("extracted_data", {}).get("total_amount")
    assert orig_total == 3810.0

    # 2. Simulate human auditor correction (Correcting total to matching PO total 3800.00)
    feedback_payload = {
        "action": "CORRECT",
        "corrections": {"total_amount": 3800.0},
        "corrected_by": "senior_auditor",
        "comments": "Corrected minor supplier surcharge to match approved PO."
    }

    # 3. Resume workflow from checkpoint using Command(resume=...)
    resumed_state = invoice_graph.invoke(
        Command(resume=feedback_payload),
        config=config
    )

    # 4. Verify revalidation executed and workflow completed
    assert resumed_state.get("revalidation_performed") is True
    assert resumed_state.get("processing_status") == "COMPLETED"

    # 5. Verify human feedback record was inserted permanently
    feedback_history = repo.get_human_feedback(invoice_id)
    assert len(feedback_history) >= 1
    assert feedback_history[-1]["action"] == "CORRECT"
    assert feedback_history[-1]["field_name"] == "total_amount"
    assert feedback_history[-1]["corrected_value"] == "3800.0"

    # 6. Verify original extracted text remains intact and unchanged
    inv_record = repo.get_invoice(invoice_id)
    assert "TOTAL AMOUNT: $3810.00" in inv_record["raw_extracted_text"]


def test_human_review_direct_approval(repo):
    """Test that human APPROVE action accepts immediately without revalidation."""
    import uuid
    uid = uuid.uuid4().hex[:8]
    content = (
        f"INVOICE NUMBER: INV-DISC-002-{uid}\n"
        "DATE: 2024-01-16\n"
        "VENDOR: Acme Industrial Supplies\n"
        "PURCHASE ORDER: PO-2024-001\n"
        "LINE ITEMS:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "SKU-1002 Industrial Forklift Battery 2.0 1200.00 2400.00\n"
        "SKU-1003 Hydraulic Jack 5-Ton 2.0 205.00 410.00\n"
        "TOTAL AMOUNT: $3810.00\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".pdf", delete=False) as f:
        f.write(content)
        path = f.name

    try:
        thread_id = f"test-thread-hil-approve-{uid}"
        invoice_id = f"inv-hil-test-002-{uid}"
        initial_state = {
            "invoice_id": invoice_id,
            "file_path": path,
            "thread_id": thread_id
        }
        config = {"configurable": {"thread_id": thread_id}}

        state_after_pause = invoice_graph.invoke(initial_state, config=config)
        assert state_after_pause.get("recommendation") == "MANUAL_REVIEW"

        # Human chooses to APPROVE despite discrepancies (e.g., authorized exception)
        feedback_payload = {
            "action": "APPROVE",
            "corrections": {},
            "corrected_by": "lead_auditor",
            "comments": "Management exception approved for vendor variance."
        }

        resumed_state = invoice_graph.invoke(
            Command(resume=feedback_payload),
            config=config
        )

        assert resumed_state.get("recommendation") == "APPROVE"
        assert resumed_state.get("revalidation_performed") is False
        assert resumed_state.get("processing_status") == "COMPLETED"
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_human_review_direct_rejection(repo):
    """Test that human REJECT action rejects immediately without revalidation."""
    import uuid
    uid = uuid.uuid4().hex[:8]
    content = (
        f"INVOICE NUMBER: INV-DISC-003-{uid}\n"
        "DATE: 2024-01-17\n"
        "VENDOR: Acme Industrial Supplies\n"
        "PURCHASE ORDER: PO-2024-001\n"
        "LINE ITEMS:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "SKU-1002 Industrial Forklift Battery 2.0 1200.00 2400.00\n"
        "SKU-1003 Hydraulic Jack 5-Ton 2.0 205.00 410.00\n"
        "TOTAL AMOUNT: $3810.00\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".pdf", delete=False) as f:
        f.write(content)
        path = f.name

    try:
        thread_id = f"test-thread-hil-reject-{uid}"
        invoice_id = f"inv-hil-test-003-{uid}"
        initial_state = {
            "invoice_id": invoice_id,
            "file_path": path,
            "thread_id": thread_id
        }
        config = {"configurable": {"thread_id": thread_id}}

        state_after_pause = invoice_graph.invoke(initial_state, config=config)
        assert state_after_pause.get("recommendation") == "MANUAL_REVIEW"

        # Human chooses to REJECT
        feedback_payload = {
            "action": "REJECT",
            "corrections": {},
            "corrected_by": "lead_auditor",
            "comments": "Unauthorized vendor price variance. Invoice rejected."
        }

        resumed_state = invoice_graph.invoke(
            Command(resume=feedback_payload),
            config=config
        )

        assert resumed_state.get("recommendation") == "REJECT"
        assert resumed_state.get("revalidation_performed") is False
        assert resumed_state.get("processing_status") == "REJECTED"
    finally:
        if os.path.exists(path):
            os.remove(path)
