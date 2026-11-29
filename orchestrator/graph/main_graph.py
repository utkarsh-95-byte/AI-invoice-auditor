"""Main LangGraph Invoice Orchestration Workflow."""

from langgraph.graph import StateGraph, END
from orchestrator.graph.state import InvoiceGraphState
from orchestrator.graph.nodes import (
    monitor_node,
    extractor_node,
    translation_node,
    parsing_node,
    data_validation_node,
    business_validation_node,
    recommendation_node,
    human_review_node,
    revalidate_node,
    report_node,
    indexing_node
)
from orchestrator.graph.edges import (
    check_duplicate_decision,
    review_decision
)
from orchestrator.persistence.checkpointer import get_checkpointer


def build_invoice_graph():
    """Build and compile the main LangGraph invoice auditor workflow."""
    builder = StateGraph(InvoiceGraphState)

    # Add all workflow nodes
    builder.add_node("monitor", monitor_node)
    builder.add_node("extractor", extractor_node)
    builder.add_node("translation", translation_node)
    builder.add_node("parsing", parsing_node)
    builder.add_node("validate_data", data_validation_node)
    builder.add_node("validate_business", business_validation_node)
    builder.add_node("generate_recommendation", recommendation_node)
    builder.add_node("human_review", human_review_node)
    builder.add_node("revalidate", revalidate_node)
    builder.add_node("report", report_node)
    builder.add_node("indexing", indexing_node)

    # Set Entry Point
    builder.set_entry_point("monitor")

    # Workflow Edges
    builder.add_conditional_edges(
        "monitor",
        check_duplicate_decision,
        {"extractor": "extractor", END: END}
    )
    builder.add_edge("extractor", "translation")
    builder.add_edge("translation", "parsing")
    builder.add_edge("parsing", "validate_data")
    builder.add_edge("validate_data", "validate_business")
    builder.add_edge("validate_business", "generate_recommendation")

    builder.add_conditional_edges(
        "generate_recommendation",
        review_decision,
        {"human_review": "human_review", "report": "report"}
    )

    builder.add_edge("human_review", "revalidate")
    builder.add_edge("revalidate", "report")
    builder.add_edge("report", "indexing")
    builder.add_edge("indexing", END)

    checkpointer = get_checkpointer()
    return builder.compile(checkpointer=checkpointer)


invoice_graph = build_invoice_graph()
