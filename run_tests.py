"""Automated Test Runner for AI Invoice Auditor."""

import os
import sys
import unittest

# Ensure invoice_auditor directory is in Python path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))


def run_all_tests():
    print("=" * 80)
    print("AI INVOICE AUDITOR - AUTOMATED TEST SUITE")
    print("=" * 80)

    # First check if pytest is installed
    try:
        import pytest
        print("Running tests via PyTest framework...")
        ret = pytest.main(["-v", "tests/"])
        return ret == 0
    except ImportError:
        print("PyTest not found in environment; executing automated tests via Python Test Runner...")

    # Discover and run tests using standard unittest
    suite = unittest.TestSuite()

    # Import test functions and adapt to TestCase
    from tests.unit.test_hashing_and_guardrails import (
        test_sha256_hashing,
        test_guardrails_benign_input,
        test_guardrails_violence_detection,
        test_guardrails_prompt_injection,
        test_guardrails_output_validation,
        test_retrieved_context_sanitization
    )
    from tests.unit.test_mcp_tools import (
        test_document_mcp_tools,
        test_translation_mcp_tools,
        test_validation_erp_mcp_tools,
        test_rag_mcp_tools,
        test_reporting_mcp_tools
    )
    from tests.unit.test_a2a_communication import (
        test_agent_cards_publishing,
        test_translation_agent_task,
        test_business_validation_agent_task,
        test_business_validation_agent_discrepancy,
        test_reporting_agent_task
    )
    from tests.unit.test_invoice_workflow import (
        test_invoice_workflow_full_approval,
        test_duplicate_detection
    )
    from tests.unit.test_human_review_and_revalidation import (
        test_human_review_pause_and_resume
    )
    from tests.unit.test_query_and_rag import (
        test_structured_query_routing,
        test_rag_open_ended_question,
        test_guardrail_blocks_unsafe_query
    )
    from tests.unit.test_litellm_gateway import (
        test_model_aliases,
        test_llm_client_completion,
        test_llm_client_embeddings
    )
    from tests.unit.test_database_persistence import (
        test_invoice_persistence_cycle
    )

    from orchestrator.clients.mcp_client import MCPClient
    from orchestrator.clients.a2a_client import A2AClient
    from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository

    class FunctionalTestSuite(unittest.TestCase):
        def test_01_sha256(self):
            test_sha256_hashing()

        def test_02_guardrails_benign(self):
            test_guardrails_benign_input()

        def test_03_guardrails_violence(self):
            test_guardrails_violence_detection()

        def test_04_guardrails_injection(self):
            test_guardrails_prompt_injection()

        def test_05_guardrails_output(self):
            test_guardrails_output_validation()

        def test_06_context_sanitization(self):
            test_retrieved_context_sanitization()

        def test_07_mcp_doc(self):
            test_document_mcp_tools(MCPClient())

        def test_08_mcp_trans(self):
            test_translation_mcp_tools(MCPClient())

        def test_09_mcp_val(self):
            test_validation_erp_mcp_tools(MCPClient())

        def test_10_mcp_rag(self):
            test_rag_mcp_tools(MCPClient())

        def test_11_mcp_rep(self):
            test_reporting_mcp_tools(MCPClient())

        def test_12_a2a_cards(self):
            test_agent_cards_publishing()

        def test_13_a2a_trans(self):
            test_translation_agent_task(A2AClient())

        def test_14_a2a_bizval(self):
            test_business_validation_agent_task(A2AClient())

        def test_15_a2a_bizval_disc(self):
            test_business_validation_agent_discrepancy(A2AClient())

        def test_16_a2a_report(self):
            test_reporting_agent_task(A2AClient())

        def test_17_workflow_full_approval(self):
            import tempfile
            content = (
                "INVOICE NUMBER: INV-2024-TEST-1\n"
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
            try:
                test_invoice_workflow_full_approval(path)
                test_duplicate_detection(path)
            finally:
                if os.path.exists(path):
                    os.remove(path)

        def test_18_hil_review_and_resume(self):
            import tempfile
            content = (
                "INVOICE NUMBER: INV-DISC-001\n"
                "DATE: 2024-01-15\n"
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
                test_human_review_pause_and_resume(path, InvoiceRepository())
            finally:
                if os.path.exists(path):
                    os.remove(path)

        def test_19_query_and_rag(self):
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
                "raw_extracted_text": "Invoice INV-RAG-100 from Acme Industrial Supplies. Total $3800.00 USD."
            })
            test_structured_query_routing(repo)
            test_rag_open_ended_question(repo)
            test_guardrail_blocks_unsafe_query()

        def test_20_litellm_gateway(self):
            test_model_aliases()
            test_llm_client_completion()
            test_llm_client_embeddings()

        def test_21_database_persistence(self):
            test_invoice_persistence_cycle(InvoiceRepository())

    suite.addTest(unittest.makeSuite(FunctionalTestSuite))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return result.wasSuccessful()


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
