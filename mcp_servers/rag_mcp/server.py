"""RAG MCP Server."""

import re
from typing import Any, Dict, List, Optional

from llm.client import get_llm_client
from mcp_servers.base_mcp import BaseMCPServer
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("rag_mcp")

server = BaseMCPServer(name="rag-mcp", port=8104)
settings = get_settings()
llm = get_llm_client()

# In-memory chunk store for fallback or local indexing
LOCAL_CHUNKS: List[Dict[str, Any]] = []


def chunk_invoice_document(text: str, invoice_id: str, chunk_size: int = 500, chunk_overlap: int = 50) -> Dict[str, Any]:
    """Split invoice text into semantic chunks."""
    if not text:
        return {"chunks": [], "count": 0}

    # Split by paragraphs or double newlines first
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks = []
    chunk_idx = 0

    for para in paragraphs:
        if len(para) <= chunk_size:
            chunk_obj = {
                "chunk_id": f"{invoice_id}-chunk-{chunk_idx}",
                "invoice_id": invoice_id,
                "text": para,
                "source_type": "invoice_text"
            }
            chunks.append(chunk_obj)
            LOCAL_CHUNKS.append(chunk_obj)
            chunk_idx += 1
        else:
            # Sub-chunk larger blocks
            words = para.split()
            current_words = []
            for w in words:
                current_words.append(w)
                if len(" ".join(current_words)) >= chunk_size:
                    chunk_text = " ".join(current_words)
                    chunk_obj = {
                        "chunk_id": f"{invoice_id}-chunk-{chunk_idx}",
                        "invoice_id": invoice_id,
                        "text": chunk_text,
                        "source_type": "invoice_text"
                    }
                    chunks.append(chunk_obj)
                    LOCAL_CHUNKS.append(chunk_obj)
                    chunk_idx += 1
                    current_words = current_words[-10:]  # overlap
            if current_words:
                chunk_obj = {
                    "chunk_id": f"{invoice_id}-chunk-{chunk_idx}",
                    "invoice_id": invoice_id,
                    "text": " ".join(current_words),
                    "source_type": "invoice_text"
                }
                chunks.append(chunk_obj)
                LOCAL_CHUNKS.append(chunk_obj)
                chunk_idx += 1

    return {"chunks": chunks, "count": len(chunks)}


def generate_embeddings(text: str) -> Dict[str, Any]:
    """Generate embedding vector using LiteLLM."""
    vec = llm.generate_embedding(text)
    return {"embedding": vec, "dimensions": len(vec)}


def retrieve_semantic_chunks(query: str, invoice_id: Optional[str] = None, top_k: int = 5) -> Dict[str, Any]:
    """Retrieve relevant chunks from Qdrant or fallback store."""
    retrieved = []

    # Attempt Qdrant search
    try:
        from qdrant_client import QdrantClient
        client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=2.0)
        query_vec = llm.generate_embedding(query)
        # Search Qdrant
        results = client.search(
            collection_name=settings.qdrant_collection,
            query_vector=query_vec,
            limit=top_k
        )
        for r in results:
            retrieved.append({
                "chunk_id": str(r.id),
                "invoice_id": r.payload.get("invoice_id", ""),
                "text": r.payload.get("chunk_text", ""),
                "score": float(r.score),
                "source_type": r.payload.get("source_type", "invoice_text")
            })
    except Exception as e:
        logger.debug(f"Qdrant retrieval error/offline: {e}. Using local store.")

    # Fallback to local store keyword/semantic matching
    if not retrieved and LOCAL_CHUNKS:
        q_words = set(re.findall(r"\w+", query.lower()))
        matched = []
        for ch in LOCAL_CHUNKS:
            if invoice_id and ch["invoice_id"] != invoice_id:
                continue
            text_words = set(re.findall(r"\w+", ch["text"].lower()))
            overlap = len(q_words.intersection(text_words))
            score = round(overlap / max(1, len(q_words)), 3)
            matched.append({**ch, "score": score})
        matched.sort(key=lambda x: x["score"], reverse=True)
        retrieved = matched[:top_k]

    return {"query": query, "chunks": retrieved, "count": len(retrieved)}


def rerank_chunks(query: str, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Rerank chunks based on query term frequency and relevance."""
    q_words = set(re.findall(r"\w+", query.lower()))
    reranked = []
    for c in chunks:
        c_text = c.get("text", "").lower()
        score = sum(1 for w in q_words if w in c_text)
        reranked.append({**c, "rerank_score": score})
    reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
    return {"reranked_chunks": reranked}


def check_index_status() -> Dict[str, Any]:
    """Check Qdrant index status."""
    try:
        from qdrant_client import QdrantClient
        client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=2.0)
        info = client.get_collection(settings.qdrant_collection)
        return {
            "status": "ready",
            "points_count": getattr(info, "points_count", 0),
            "collection": settings.qdrant_collection
        }
    except Exception as e:
        return {"status": "offline_or_empty", "error": str(e), "local_chunks_cached": len(LOCAL_CHUNKS)}


# Register tools
server.register_tool(
    name="chunk_invoice_document",
    description="Segment invoice text into chunks for vector indexing",
    input_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "invoice_id": {"type": "string"},
            "chunk_size": {"type": "integer", "default": 500}
        },
        "required": ["text", "invoice_id"]
    },
    handler=chunk_invoice_document
)
server.register_tool(
    name="generate_embeddings",
    description="Generate vector embeddings for input text",
    input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    handler=generate_embeddings
)
server.register_tool(
    name="retrieve_semantic_chunks",
    description="Retrieve semantic chunks for query from vector index",
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "invoice_id": {"type": "string"},
            "top_k": {"type": "integer", "default": 5}
        },
        "required": ["query"]
    },
    handler=retrieve_semantic_chunks
)
server.register_tool(
    name="rerank_chunks",
    description="Rerank candidate chunks according to query context",
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "chunks": {"type": "array", "items": {"type": "object"}}
        },
        "required": ["query", "chunks"]
    },
    handler=rerank_chunks
)
server.register_tool(
    name="check_index_status",
    description="Check the status of the Qdrant vector index",
    input_schema={"type": "object", "properties": {}},
    handler=check_index_status
)

app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8104)
