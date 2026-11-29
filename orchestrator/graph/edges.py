"""Conditional edge routing functions for LangGraph invoice workflow."""

from langgraph.graph import END

from orchestrator.graph.state import InvoiceGraphState


def check_duplicate_decision(state: InvoiceGraphState) -> str:
    """If file is duplicate, terminate workflow immediately."""
    if state.get("is_duplicate"):
        return END
    return "extractor"


def review_decision(state: InvoiceGraphState) -> str:
    """If invoice requires human review, route to human_review interrupt node."""
    if state.get("requires_human_review"):
        return "human_review"
    return "report"
