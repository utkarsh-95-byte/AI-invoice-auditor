"""RAG domain schemas."""

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class QueryRoutingEnum(str, Enum):
    STRUCTURED = "STRUCTURED"
    RAG = "RAG"


class QuestionRequest(BaseModel):
    """User question submitted to the Auditor RAG / Query system."""
    question: str
    invoice_id: Optional[str] = None
    vendor_filter: Optional[str] = None
    user_id: Optional[str] = "auditor"


class RetrievedChunk(BaseModel):
    """Semantic chunk retrieved from Qdrant vector store."""
    chunk_id: str
    invoice_id: str
    source_type: str  # "invoice_text" | "audit_report"
    text: str
    score: float = 0.0
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ReflectionScore(BaseModel):
    """RAG Triad evaluation scores."""
    context_relevance: float = 0.0
    groundedness: float = 0.0
    answer_relevance: float = 0.0
    average_score: float = 0.0
    passed: bool = False
    critique: str = ""


class QueryResponse(BaseModel):
    """Final answer returned to user."""
    question: str
    routing: QueryRoutingEnum
    answer: str
    sources: List[str] = Field(default_factory=list)
    retrieved_chunks: List[RetrievedChunk] = Field(default_factory=list)
    reflection: Optional[ReflectionScore] = None
    cache_hit: bool = False
    retry_count: int = 0
    guardrail_status: str = "PASSED"
