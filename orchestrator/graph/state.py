"""LangGraph workflow typed state definitions."""

from typing import TypedDict, List, Dict, Any, Optional


class InvoiceGraphState(TypedDict, total=False):
    """Complete typed state for LangGraph invoice workflow."""
    invoice_id: str
    file_path: str
    file_checksum: str
    is_duplicate: bool
    existing_invoice: Optional[Dict[str, Any]]
    doc_type: str
    extraction_method: str
    raw_extracted_text: str
    extracted_data: Dict[str, Any]
    source_language: str
    translated_text: str
    translation_confidence: float
    data_validation: Dict[str, Any]
    business_validation: Dict[str, Any]
    discrepancies: List[Dict[str, Any]]
    recommendation: str
    recommendation_reason: str
    requires_human_review: bool
    human_feedback: Optional[Dict[str, Any]]
    revalidation_performed: bool
    review_count: int
    edits_history: List[Dict[str, Any]]
    final_report_json: str
    final_report_html: str
    indexing_status: str
    processing_status: str
    error_message: Optional[str]
    thread_id: str
    retry_count: int
    trace_id: str


class QueryGraphState(TypedDict, total=False):
    """Complete typed state for Query and RAG subgraph."""
    question: str
    invoice_id: Optional[str]
    routing: str  # "STRUCTURED" | "RAG"
    sql_query_result: Optional[str]
    retrieved_chunks: List[Dict[str, Any]]
    reranked_context: str
    generated_answer: str
    reflection_scores: Dict[str, Any]
    retry_count: int
    cache_hit: bool
    guardrail_status: str
    final_response: str
    trace_id: str
