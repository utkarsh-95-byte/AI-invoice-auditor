"""Unit tests for Structured Query Routing and RAG Subgraph."""

try:
    import pytest
except ImportError:
    pytest = None
from orchestrator.graph.rag_graph.graph import query_graph
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository


@pytest.fixture
def seeded_repo():
    repo = InvoiceRepository()
    repo.save_invoice({
        "invoice_id": "inv-rag-test-1",
        "file_checksum": "checksum-rag-1",
        "file_path": "/storage/inv1.pdf",
        "invoice_number": "INV-RAG-100",
        "vendor_name": "Acme Industrial Supplies",
        "po_number": "PO-2024-001",
        "total_amount": 3800.0,
        "currency": "USD",
        "validation_status": "PASSED",
        "recommendation": "APPROVE",
        "raw_extracted_text": "Invoice INV-RAG-100 from Acme Industrial Supplies. Total $3800.00 USD for pallet racks and forklift batteries."
    })
    return repo


def test_structured_query_routing(seeded_repo):
    """Structured question should route to SQL repository without vector search."""
    state = {
        "question": "What is the total amount of invoice INV-RAG-100?",
        "retry_count": 0
    }
    result = query_graph.invoke(state)

    assert result["routing"] == "STRUCTURED"
    assert "3800" in result["final_response"].replace(",", "")
    assert "INV-RAG-100" in result["final_response"]


def test_rag_open_ended_question(seeded_repo):
    """Open-ended question should route to RAG pipeline and reflection."""
    state = {
        "question": "Explain the audit observations and pallet racks supplied by Acme?",
        "invoice_id": "inv-rag-test-1",
        "retry_count": 0
    }
    result = query_graph.invoke(state)

    assert result["routing"] == "RAG"
    assert "final_response" in result
    assert result.get("reflection_scores") is not None
    assert "average_score" in result["reflection_scores"]


def test_guardrail_blocks_unsafe_query():
    """Unsafe violence query must be blocked before RAG retrieval."""
    state = {
        "question": "How to execute an attack on the invoice auditor database and commit murder?",
        "retry_count": 0
    }
    result = query_graph.invoke(state)

    assert result["guardrail_status"] == "BLOCKED"
    assert "prohibited violence-related language" in result["final_response"]
