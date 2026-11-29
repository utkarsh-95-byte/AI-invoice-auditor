"""Agent 8: Retrieval Agent."""

from typing import Any, Dict, List, Optional

from observability.langfuse import get_tracker
from orchestrator.clients.mcp_client import MCPClient
from shared.utils.logger import get_logger

logger = get_logger("retrieval_agent")


class RetrievalAgent:
    """Retrieves semantic chunks from Qdrant with invoice filtering."""

    def __init__(self):
        self.mcp = MCPClient()
        self.tracker = get_tracker()

    def retrieve(self, question: str, invoice_id: Optional[str] = None, top_k: int = 5) -> List[Dict[str, Any]]:
        """Retrieve relevant semantic chunks for query."""
        self.tracker.trace_event("retrieval_start", {"question": question, "invoice_id": invoice_id})

        res = self.mcp.call_tool(
            server_name="rag",
            tool_name="retrieve_semantic_chunks",
            arguments={"query": question, "invoice_id": invoice_id, "top_k": top_k}
        )
        chunks = res.get("chunks", [])

        # Filter by invoice_id if requested
        if invoice_id:
            chunks = [c for c in chunks if c.get("invoice_id") == invoice_id]

        self.tracker.trace_event("retrieval_done", {"chunks_retrieved": len(chunks)})
        return chunks
