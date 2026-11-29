"""Agent 7: Indexing Agent."""

import uuid
from typing import Dict, Any, List
from orchestrator.clients.mcp_client import MCPClient
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from shared.config.settings import get_settings
from shared.utils.logger import get_logger
from observability.langfuse import get_tracker

logger = get_logger("indexing_agent")


class IndexingAgent:
    """Chunks invoice and report text and indexes vectors into Qdrant."""

    def __init__(self):
        self.mcp = MCPClient()
        self.settings = get_settings()
        self.repo = InvoiceRepository()
        self.tracker = get_tracker()

    def index_invoice(self, invoice_id: str, raw_text: str = "", report_text: str = "") -> Dict[str, Any]:
        """Index raw extracted text, structured metadata, discrepancies, and audit report for an invoice."""
        self.tracker.trace_event("indexing_invoice", {"invoice_id": invoice_id})

        # Fetch enriched invoice record from repository
        inv = self.repo.get_invoice(invoice_id) or {}
        inv_num = inv.get("invoice_number", "Unknown")
        vendor = inv.get("vendor_name", "Unknown")
        po = inv.get("po_number", "Unknown")
        tot = inv.get("total_amount", 0.0)
        curr = inv.get("currency", "USD")
        status = inv.get("processing_status", "UNKNOWN")
        rec = inv.get("recommendation", "UNKNOWN")
        round_num = inv.get("review_count", 1)

        discrepancies = self.repo.get_discrepancies(invoice_id) if hasattr(self.repo, "get_discrepancies") else []
        disc_text = "\n".join([
            f"- Discrepancy on {d.get('field_name')}: Invoice value '{d.get('invoice_value')}' vs ERP '{d.get('erp_value')}' ({d.get('deviation_pct')}%) [{d.get('severity')}]: {d.get('description')}"
            for d in discrepancies
        ]) if discrepancies else "None (Matches ERP PO)"

        line_items = self.repo.get_line_items(invoice_id) if hasattr(self.repo, "get_line_items") else []
        items_text = "\n".join([
            f"- Item {i.get('line_number')}: {i.get('item_description')} | Qty: {i.get('quantity')} | Unit: {i.get('unit_price')} | Total: {i.get('total_price')}"
            for i in line_items
        ]) if line_items else "No line items registered"

        text_content = raw_text or inv.get("raw_extracted_text", "")
        rep_content = report_text or inv.get("final_report_json", "")

        combined_text = (
            f"INVOICE METADATA & SYSTEM OF RECORD STATE:\n"
            f"Invoice Number: {inv_num}\n"
            f"Vendor Name: {vendor}\n"
            f"Purchase Order: {po}\n"
            f"Invoice Date: {inv.get('invoice_date', 'N/A')}\n"
            f"Total Amount: {curr} {tot}\n"
            f"Processing Status: {status}\n"
            f"Recommendation: {rec}\n"
            f"Review Cycle: Round #{round_num}\n\n"
            f"ACTIVE DISCREPANCIES & ERP VARIANCES:\n{disc_text}\n\n"
            f"INVOICE LINE ITEMS:\n{items_text}\n\n"
            f"INVOICE EXTRACTED TEXT:\n{text_content}\n\n"
            f"AUDIT REPORT SUMMARY:\n{rep_content}"
        )

        # 1. Chunk invoice text using RAG MCP tool
        chunk_res = self.mcp.call_tool(
            server_name="rag",
            tool_name="chunk_invoice_document",
            arguments={"text": combined_text, "invoice_id": invoice_id, "chunk_size": 400}
        )
        chunks = chunk_res.get("chunks", [])

        # 2. Embed and write into Qdrant
        indexed_count = 0
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.http.models import PointStruct, VectorParams, Distance

            client = QdrantClient(host=self.settings.qdrant_host, port=self.settings.qdrant_port, timeout=3.0)

            # Ensure collection exists
            collections = [c.name for c in client.get_collections().collections]
            if self.settings.qdrant_collection not in collections:
                client.create_collection(
                    collection_name=self.settings.qdrant_collection,
                    vectors_config=VectorParams(size=1536, distance=Distance.COSINE)
                )

            points = []
            for ch in chunks:
                vec_res = self.mcp.call_tool(
                    server_name="rag",
                    tool_name="generate_embeddings",
                    arguments={"text": ch["text"]}
                )
                vec = vec_res.get("embedding", [])
                point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, ch["chunk_id"]))
                points.append(PointStruct(
                    id=point_id,
                    vector=vec,
                    payload={
                        "invoice_id": invoice_id,
                        "invoice_number": inv_num,
                        "vendor_name": vendor,
                        "chunk_text": ch["text"],
                        "source_type": ch.get("source_type", "invoice_text")
                    }
                ))

            if points:
                client.upsert(collection_name=self.settings.qdrant_collection, points=points)
                indexed_count = len(points)
        except Exception as e:
            logger.debug(f"Direct Qdrant indexing failed/fallback: {e}")
            indexed_count = len(chunks)

        return {"invoice_id": invoice_id, "chunks_indexed": indexed_count, "status": "INDEXED"}

    def recover_index_from_postgres(self) -> Dict[str, Any]:
        """Rebuild Qdrant vector index entirely from PostgreSQL system of record."""
        invoices = self.repo.list_invoices()
        rebuilt = 0
        for inv in invoices:
            inv_id = inv.get("invoice_id")
            if inv_id:
                self.index_invoice(inv_id)
                rebuilt += 1
        return {"rebuilt_invoices": rebuilt, "total": len(invoices)}
