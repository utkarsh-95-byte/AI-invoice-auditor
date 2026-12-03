"""Agent 9: Augmentation Agent."""

from typing import Any, Dict, List

from guardrails.guardrail_service import GuardrailService
from observability.langfuse import get_tracker
from orchestrator.clients.mcp_client import MCPClient
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository


class AugmentationAgent:
    """Reranks retrieved chunks, treats them as untrusted data, and formats context."""

    def __init__(self, guardrails: GuardrailService = None):
        self.mcp = MCPClient()
        self.repo = InvoiceRepository()
        self.guardrails = guardrails or GuardrailService()
        self.tracker = get_tracker()

    def augment_context(self, question: str, chunks: List[Dict[str, Any]]) -> str:
        """Rerank and assemble clean context for generation combining real-time PostgreSQL state and Qdrant chunks."""
        # 1. Fetch Real-time PostgreSQL Audit Records
        invoices = self.repo.list_invoices()
        db_summary_lines = []
        for inv in invoices:
            inv_id = inv.get("invoice_id")
            disc_list = self.repo.get_discrepancies(inv_id) if hasattr(self.repo, "get_discrepancies") else []
            disc_desc = "; ".join([f"{d.get('field_name')} ({d.get('severity')}: {d.get('description')})" for d in disc_list]) if disc_list else "None (Matches ERP)"
            line = (
                f"• Invoice {inv.get('invoice_number') or 'PENDING'} | Vendor: {inv.get('vendor_name') or 'N/A'} | "
                f"PO: {inv.get('po_number') or 'N/A'} | Total: {inv.get('currency') or 'USD'} {inv.get('total_amount') or 0.0} | "
                f"Status: {inv.get('processing_status') or 'N/A'} | Recommendation: {inv.get('recommendation') or 'N/A'} "
                f"(Round #{inv.get('review_count') or 1}) | Discrepancies: {disc_desc}"
            )
            db_summary_lines.append(line)

        realtime_section = "[REAL-TIME SYSTEM OF RECORD AUDIT STATE (PostgreSQL)]\n" + (
            "\n".join(db_summary_lines) if db_summary_lines else "No invoices currently recorded in PostgreSQL."
        )

        if not chunks:
            return realtime_section

        # 2. Rerank chunks using RAG MCP tool
        rerank_res = self.mcp.call_tool(
            server_name="rag",
            tool_name="rerank_chunks",
            arguments={"query": question, "chunks": chunks}
        )
        ranked = rerank_res.get("reranked_chunks", chunks)

        # 3. Extract texts and sanitize (treat as untrusted context)
        raw_texts = [c.get("text", "") for c in ranked[:5]]
        sanitized_texts = self.guardrails.sanitize_retrieved_context(raw_texts)

        # 4. Assemble formatted evidence
        context_blocks = []
        for idx, (chunk, text) in enumerate(zip(ranked[:5], sanitized_texts), 1):
            inv_id = chunk.get("invoice_id", "Unknown")
            source = chunk.get("source_type", "doc")
            context_blocks.append(f"[Document Evidence #{idx} | Invoice: {inv_id} | Source: {source}]\n{text}")

        chunks_section = "[RETRIEVED DOCUMENT CHUNKS (Qdrant)]\n" + "\n\n".join(context_blocks)
        combined_context = f"{realtime_section}\n\n{chunks_section}"
        self.tracker.trace_event("augmentation_done", {"chunks_used": len(context_blocks)})
        return combined_context
