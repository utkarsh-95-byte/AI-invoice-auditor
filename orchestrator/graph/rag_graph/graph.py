"""RAG and Query LangGraph Subgraph."""

from typing import Any, Dict

from langgraph.graph import END, StateGraph

from cache.rag_cache import RAGCache
from guardrails.guardrail_service import GuardrailService
from orchestrator.graph.rag_graph.augmentation import AugmentationAgent
from orchestrator.graph.rag_graph.generation import GenerationAgent
from orchestrator.graph.rag_graph.reflection import ReflectionAgent
from orchestrator.graph.rag_graph.retrieval import RetrievalAgent
from orchestrator.graph.state import QueryGraphState
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("query_rag_graph")

retrieval_agent = RetrievalAgent()
augmentation_agent = AugmentationAgent()
generation_agent = GenerationAgent()
reflection_agent = ReflectionAgent()
guardrails = GuardrailService()
rag_cache = RAGCache(guardrails)
repo = InvoiceRepository()
settings = get_settings()


def classify_and_guard_node(state: QueryGraphState) -> Dict[str, Any]:
    """Stage 1: Input guardrail and question classification (Structured vs RAG)."""
    question = state["question"]

    # 1. Input Guardrail
    is_safe, msg, meta = guardrails.validate_input(question)
    if not is_safe:
        return {
            "guardrail_status": "BLOCKED",
            "final_response": msg,
            "routing": "STRUCTURED"
        }

    # 2. Heuristic query router: structured vs open-ended
    q_lower = question.lower()
    structured_keywords = ["total amount", "vendor", "po number", "date", "status", "currency", "list invoices", "how many"]
    is_structured = any(k in q_lower for k in structured_keywords) and not any(k in q_lower for k in ["why", "explain", "compare", "summary", "reason"])

    routing = "STRUCTURED" if is_structured else "RAG"
    return {
        "guardrail_status": "PASSED",
        "routing": routing,
        "retry_count": state.get("retry_count", 0)
    }


def sql_query_node(state: QueryGraphState) -> Dict[str, Any]:
    """Execute safe parameterized SQL/repository query with deterministic synthesis before LLM fallback."""
    from llm.client import synthesize_rag_answer

    question = state["question"]

    # Augment real-time PostgreSQL context
    context = augmentation_agent.augment_context(question, [])
    deterministic_ans = synthesize_rag_answer(question, context)
    if deterministic_ans and not deterministic_ans.startswith("Insufficient context") and "Please refine your query" not in deterministic_ans:
        return {"final_response": deterministic_ans, "generated_answer": deterministic_ans}

    ans = generation_agent.generate_answer(question, context)
    return {"final_response": ans, "generated_answer": ans}


def check_cache_node(state: QueryGraphState) -> Dict[str, Any]:
    """Check Redis cache for previously validated answers."""
    cached = rag_cache.get_cached_answer(state["question"], state.get("invoice_id"))
    if cached:
        return {
            "cache_hit": True,
            "final_response": cached.get("answer", ""),
            "generated_answer": cached.get("answer", ""),
            "reflection_scores": cached.get("scores", {"context_relevance": 1.0, "groundedness": 1.0, "answer_relevance": 1.0, "passed": True})
        }
    return {"cache_hit": False}


def retrieve_node(state: QueryGraphState) -> Dict[str, Any]:
    """Retrieve semantic chunks."""
    chunks = retrieval_agent.retrieve(state["question"], state.get("invoice_id"))
    return {"retrieved_chunks": chunks}


def augment_node(state: QueryGraphState) -> Dict[str, Any]:
    """Rerank and assemble context."""
    context = augmentation_agent.augment_context(state["question"], state.get("retrieved_chunks", []))
    return {"reranked_context": context}


def generate_node(state: QueryGraphState) -> Dict[str, Any]:
    """Generate answer using LiteLLM."""
    ans = generation_agent.generate_answer(state["question"], state.get("reranked_context", ""))
    return {"generated_answer": ans}


def reflect_node(state: QueryGraphState) -> Dict[str, Any]:
    """Evaluate generated answer against RAG Triad."""
    scores = reflection_agent.evaluate(
        question=state["question"],
        context=state.get("reranked_context", ""),
        answer=state.get("generated_answer", "")
    )
    current_retry = state.get("retry_count", 0)
    passed = scores.get("passed", False) or current_retry >= settings.rag_max_retries

    final_ans = state.get("generated_answer", "")
    if not passed and current_retry >= settings.rag_max_retries:
        final_ans = "Unable to find sufficient grounded evidence in processed invoices to verify this response."

    # Stage 3: Output guardrail
    is_safe, msg, _ = guardrails.validate_output(final_ans)
    if not is_safe:
        final_ans = msg

    # Cache if passed
    if scores.get("passed", False):
        rag_cache.cache_answer(state["question"], {"answer": final_ans, "scores": scores}, state.get("invoice_id"))

    return {
        "reflection_scores": scores,
        "retry_count": current_retry + 1,
        "final_response": final_ans
    }


def route_decision(state: QueryGraphState) -> str:
    if state.get("guardrail_status") == "BLOCKED":
        return END
    if state.get("routing") == "STRUCTURED":
        return "sql_query"
    return "check_cache"


def cache_decision(state: QueryGraphState) -> str:
    if state.get("cache_hit"):
        return END
    return "retrieve"


def retry_decision(state: QueryGraphState) -> str:
    scores = state.get("reflection_scores", {})
    retries = state.get("retry_count", 0)
    if scores.get("passed", False) or retries >= settings.rag_max_retries:
        return END
    return "retrieve"


def build_query_rag_graph():
    """Compile the LangGraph RAG subgraph."""
    builder = StateGraph(QueryGraphState)

    builder.add_node("classify", classify_and_guard_node)
    builder.add_node("sql_query", sql_query_node)
    builder.add_node("check_cache", check_cache_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("augment", augment_node)
    builder.add_node("generate", generate_node)
    builder.add_node("reflect", reflect_node)

    builder.set_entry_point("classify")

    builder.add_conditional_edges(
        "classify",
        route_decision,
        {"sql_query": "sql_query", "check_cache": "check_cache", END: END}
    )
    builder.add_edge("sql_query", END)

    builder.add_conditional_edges(
        "check_cache",
        cache_decision,
        {"retrieve": "retrieve", END: END}
    )
    builder.add_edge("retrieve", "augment")
    builder.add_edge("augment", "generate")
    builder.add_edge("generate", "reflect")

    builder.add_conditional_edges(
        "reflect",
        retry_decision,
        {"retrieve": "retrieve", END: END}
    )

    return builder.compile()


query_graph = build_query_rag_graph()
