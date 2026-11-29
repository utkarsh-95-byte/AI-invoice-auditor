"""RAG Question Answering and Index Recovery API endpoints."""

from fastapi import APIRouter

from orchestrator.graph.rag_graph.graph import query_graph
from orchestrator.graph.rag_graph.indexing import IndexingAgent
from shared.schemas.rag import QueryResponse, QuestionRequest

router = APIRouter(prefix="/query", tags=["Query and RAG"])
indexing_agent = IndexingAgent()


@router.post("", response_model=QueryResponse)
def ask_question(request: QuestionRequest):
    """
    Query the Auditor RAG pipeline.
    Routes structured questions to SQL repository and open-ended questions to Qdrant RAG.
    Applies RAI guardrails, Redis caching, and Reflection evaluation.
    """
    initial_state = {
        "question": request.question,
        "invoice_id": request.invoice_id,
        "retry_count": 0
    }
    result = query_graph.invoke(initial_state)

    return QueryResponse(
        question=request.question,
        routing=result.get("routing", "RAG"),
        answer=result.get("final_response", ""),
        retrieved_chunks=result.get("retrieved_chunks", []),
        reflection=result.get("reflection_scores"),
        cache_hit=result.get("cache_hit", False),
        retry_count=result.get("retry_count", 0),
        guardrail_status=result.get("guardrail_status", "PASSED")
    )


@router.post("/rebuild-index")
def rebuild_index():
    """Trigger complete recovery of Qdrant vector index from PostgreSQL system of record."""
    res = indexing_agent.recover_index_from_postgres()
    return {"status": "SUCCESS", "details": res}
