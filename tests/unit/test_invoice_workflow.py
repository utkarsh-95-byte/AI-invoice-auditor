"""Unit tests for LangGraph Invoice Workflow execution."""

import os
import tempfile
try:
    import pytest
except ImportError:
    pytest = None
from orchestrator.graph.main_graph import invoice_graph
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository


@pytest.fixture
def sample_invoice_file():
    """Create a temporary text invoice file for testing."""
    import uuid
    uid = uuid.uuid4().hex[:8]
    content = (
        f"INVOICE NUMBER: INV-2024-TEST-{uid}\n"
        "DATE: 2024-01-15\n"
        "VENDOR: Acme Industrial Supplies\n"
        "PURCHASE ORDER: PO-2024-001\n"
        "LINE ITEMS:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "SKU-1002 Industrial Forklift Battery 2.0 1200.00 2400.00\n"
        "SKU-1003 Hydraulic Jack 5-Ton 2.0 200.00 400.00\n"
        "TOTAL AMOUNT: $3800.00\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".pdf", delete=False) as f:
        f.write(content)
        path = f.name
    yield path
    if os.path.exists(path):
        os.remove(path)


def test_invoice_workflow_full_approval(sample_invoice_file):
    """Test full workflow on matching invoice producing APPROVE recommendation."""
    import uuid
    uid = uuid.uuid4().hex[:8]
    thread_id = f"test-thread-full-appr-{uid}"
    initial_state = {
        "invoice_id": f"test-inv-{uid}",
        "file_path": sample_invoice_file,
        "thread_id": thread_id
    }
    config = {"configurable": {"thread_id": thread_id}}

    state = invoice_graph.invoke(initial_state, config=config)

    assert state.get("is_duplicate") is False
    assert state.get("recommendation") == "APPROVE"
    assert state.get("requires_human_review") is False
    assert state.get("processing_status") == "COMPLETED"
    assert len(state.get("discrepancies", [])) == 0


def test_duplicate_detection(sample_invoice_file):
    """Test that reprocessing identical invoice is immediately intercepted."""
    thread_id_1 = "test-thread-dup-1"
    initial_state_1 = {
        "invoice_id": "test-inv-dup-1",
        "file_path": sample_invoice_file,
        "thread_id": thread_id_1
    }
    config1 = {"configurable": {"thread_id": thread_id_1}}
    # First processing
    invoice_graph.invoke(initial_state_1, config=config1)

    # Second processing with same file content (same checksum)
    thread_id_2 = "test-thread-dup-2"
    initial_state_2 = {
        "invoice_id": "test-inv-dup-2",
        "file_path": sample_invoice_file,
        "thread_id": thread_id_2
    }
    config2 = {"configurable": {"thread_id": thread_id_2}}
    state_2 = invoice_graph.invoke(initial_state_2, config=config2)

    assert state_2.get("is_duplicate") is True
    assert state_2.get("processing_status") == "SKIPPED_DUPLICATE"
