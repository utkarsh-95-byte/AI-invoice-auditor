"""Human-in-the-loop review and feedback API endpoints."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, status
from langgraph.types import Command
from pydantic import BaseModel, Field

from orchestrator.graph.main_graph import invoice_graph
from orchestrator.graph.rag_graph.indexing import IndexingAgent
from orchestrator.persistence.repositories.invoice_repository import (
    IN_FLIGHT_STATUSES,
    InvoiceRepository,
)
from shared.utils.logger import get_logger

router = APIRouter(prefix="/feedback", tags=["Human Review"])
repo = InvoiceRepository()
indexing_agent = IndexingAgent()
logger = get_logger("feedback_api")


class FeedbackSubmission(BaseModel):
    invoice_id: str
    action: str = Field(..., description="APPROVE | REJECT | REVALIDATE | CORRECT")
    corrections: Dict[str, Any] = Field(default_factory=dict, description="Field-level corrections")
    corrected_by: str = "auditor"
    comments: Optional[str] = None


@router.get("/pending")
def get_pending_reviews():
    """Retrieve all invoices requiring human auditor intervention."""
    return repo.list_pending_reviews()


@router.post("/submit")
def submit_human_feedback(submission: FeedbackSubmission):
    """
    Submit human review decision:
    - APPROVE: Accept invoice directly without revalidation.
    - REJECT: Formally reject invoice without revalidation.
    - REVALIDATE: Submit field edits; requires all mandatory fields to have values; revalidates against ERP.
    """
    invoice_id = submission.invoice_id
    inv = repo.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found.")

    if inv.get("processing_status") in IN_FLIGHT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invoice '{invoice_id}' is currently {inv.get('processing_status')}. Wait until processing finishes.",
        )

    action = submission.action.upper()
    if action == "CORRECT":
        action = "REVALIDATE"

    # 1. Action: DIRECT APPROVE - accept without revalidation
    if action == "APPROVE":
        if "line_items" in submission.corrections:
            new_lines = submission.corrections["line_items"]
            repo.save_line_items(invoice_id, new_lines)
            repo.save_human_feedback(
                invoice_id=invoice_id,
                action="APPROVE_EDIT",
                field_name="line_items",
                original_value=str(inv.get("line_items", [])),
                corrected_value=str(new_lines),
                corrected_by=submission.corrected_by,
                comments=submission.comments
            )
            inv["line_items"] = new_lines

        for field, new_val in submission.corrections.items():
            if field == "line_items":
                continue
            orig_val = str(inv.get(field, ""))
            repo.save_human_feedback(
                invoice_id=invoice_id,
                action="APPROVE_EDIT",
                field_name=field,
                original_value=orig_val,
                corrected_value=str(new_val),
                corrected_by=submission.corrected_by,
                comments=submission.comments
            )
        repo.save_human_feedback(
            invoice_id=invoice_id,
            action="APPROVE",
            field_name="general",
            original_value=inv.get("recommendation", "MANUAL_REVIEW"),
            corrected_value="APPROVE",
            corrected_by=submission.corrected_by,
            comments=submission.comments or "Approved by auditor without revalidation."
        )

        effective_inv = {**inv, **{k: v for k, v in submission.corrections.items() if k != "line_items"}}
        if "line_items" in submission.corrections:
            effective_inv["line_items"] = submission.corrections["line_items"]
        repo.save_invoice({
            "invoice_id": invoice_id,
            "file_path": inv.get("file_path", ""),
            "file_checksum": inv.get("file_checksum", ""),
            "invoice_number": effective_inv.get("invoice_number"),
            "vendor_name": effective_inv.get("vendor_name"),
            "po_number": effective_inv.get("po_number"),
            "invoice_date": effective_inv.get("invoice_date"),
            "currency": effective_inv.get("currency", "USD"),
            "total_amount": effective_inv.get("total_amount"),
            "raw_extracted_text": inv.get("raw_extracted_text", ""),
            "translated_text": inv.get("translated_text"),
            "line_items": effective_inv.get("line_items", []),
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
            "review_count": inv.get("review_count", 1)
        })
        # Clear discrepancies upon auditor approval
        repo.save_discrepancies(invoice_id, [])

        from orchestrator.graph.nodes import report_node
        current_state = {
            "invoice_id": invoice_id,
            "extracted_data": effective_inv,
            "file_checksum": inv.get("file_checksum", ""),
            "raw_extracted_text": inv.get("raw_extracted_text", ""),
            "translated_text": inv.get("translated_text"),
            "recommendation": "APPROVE",
            "recommendation_reason": submission.comments or "Approved by auditor without revalidation.",
            "discrepancies": [],
            "review_count": inv.get("review_count", 1),
            "requires_human_review": False
        }
        try:
            report_node(current_state)
        except Exception as e:
            logger.warning(f"Failed to generate updated report on approval: {e}")

        # Attempt to resume graph checkpoint in background if paused
        thread_id = inv.get("thread_id") or f"thread-{invoice_id}"
        try:
            invoice_graph.invoke(Command(resume={"action": "APPROVE", "corrections": submission.corrections}), config={"configurable": {"thread_id": thread_id}})
        except Exception:
            pass

        try:
            indexing_agent.index_invoice(invoice_id)
        except Exception as e:
            logger.debug(f"Async Qdrant re-index on approve failed: {e}")

        return {
            "invoice_id": invoice_id,
            "status": "COMPLETED",
            "action": "APPROVE",
            "new_recommendation": "APPROVE",
            "discrepancies": [],
            "review_count": inv.get("review_count", 1),
            "corrections_recorded": submission.corrections
        }

    # 2. Action: DIRECT REJECT - reject without revalidation
    if action == "REJECT":
        repo.save_human_feedback(
            invoice_id=invoice_id,
            action="REJECT",
            field_name="general",
            original_value=inv.get("recommendation", "MANUAL_REVIEW"),
            corrected_value="REJECT",
            corrected_by=submission.corrected_by,
            comments=submission.comments or "Rejected by auditor without revalidation."
        )
        repo.save_invoice({
            "invoice_id": invoice_id,
            "file_path": inv.get("file_path", ""),
            "file_checksum": inv.get("file_checksum", ""),
            "invoice_number": inv.get("invoice_number"),
            "vendor_name": inv.get("vendor_name"),
            "po_number": inv.get("po_number"),
            "invoice_date": inv.get("invoice_date"),
            "currency": inv.get("currency", "USD"),
            "total_amount": inv.get("total_amount"),
            "raw_extracted_text": inv.get("raw_extracted_text", ""),
            "translated_text": inv.get("translated_text"),
            "line_items": inv.get("line_items", []),
            "validation_status": "FAILED",
            "recommendation": "REJECT",
            "processing_status": "REJECTED",
            "review_count": inv.get("review_count", 1)
        })

        from orchestrator.graph.nodes import report_node
        current_state = {
            "invoice_id": invoice_id,
            "extracted_data": inv,
            "file_path": inv.get("file_path", ""),
            "file_checksum": inv.get("file_checksum", ""),
            "raw_extracted_text": inv.get("raw_extracted_text", ""),
            "translated_text": inv.get("translated_text"),
            "recommendation": "REJECT",
            "recommendation_reason": submission.comments or "Rejected by auditor without revalidation.",
            "discrepancies": inv.get("discrepancies", []),
            "review_count": inv.get("review_count", 1),
            "requires_human_review": False
        }
        try:
            report_node(current_state)
        except Exception as e:
            logger.warning(f"Failed to generate updated report on rejection: {e}")

        thread_id = inv.get("thread_id") or f"thread-{invoice_id}"
        try:
            invoice_graph.invoke(Command(resume={"action": "REJECT", "corrections": {}}), config={"configurable": {"thread_id": thread_id}})
        except Exception:
            pass

        try:
            indexing_agent.index_invoice(invoice_id)
        except Exception as e:
            logger.debug(f"Async Qdrant re-index on approve failed: {e}")

        return {
            "invoice_id": invoice_id,
            "status": "REJECTED",
            "action": "REJECT",
            "new_recommendation": "REJECT",
            "discrepancies": inv.get("discrepancies", []),
            "review_count": inv.get("review_count", 1),
            "corrections_recorded": {}
        }

    # 3. Action: REVALIDATE - User submits edits to revalidate against ERP
    effective_fields = {
        "invoice_number": inv.get("invoice_number"),
        "vendor_name": inv.get("vendor_name"),
        "po_number": inv.get("po_number"),
        "invoice_date": inv.get("invoice_date"),
        "total_amount": inv.get("total_amount"),
        "currency": inv.get("currency"),
        **{k: v for k, v in submission.corrections.items() if k != "line_items"}
    }
    required_fields = ["invoice_number", "vendor_name", "po_number", "invoice_date", "total_amount", "currency"]
    missing = [f for f in required_fields if effective_fields.get(f) is None or str(effective_fields.get(f)).strip() == ""]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Revalidation requires non-empty values for all required fields: {', '.join(missing)}"
        )

    # Line items from corrections or existing invoice
    current_line_items = submission.corrections.get("line_items") or inv.get("line_items", [])
    if "line_items" in submission.corrections:
        repo.save_line_items(invoice_id, current_line_items)

    from orchestrator.graph.nodes import report_node, revalidate_node
    feedback_payload = {
        "action": "REVALIDATE",
        "corrections": submission.corrections,
        "corrected_by": submission.corrected_by,
        "comments": submission.comments
    }

    current_state = {
        "invoice_id": invoice_id,
        "extracted_data": {
            "invoice_number": effective_fields.get("invoice_number"),
            "vendor_name": effective_fields.get("vendor_name"),
            "po_number": effective_fields.get("po_number"),
            "invoice_date": effective_fields.get("invoice_date"),
            "total_amount": effective_fields.get("total_amount"),
            "currency": effective_fields.get("currency"),
            "line_items": current_line_items
        },
        "human_feedback": feedback_payload,
        "file_path": inv.get("file_path", ""),
        "file_checksum": inv.get("file_checksum", ""),
        "raw_extracted_text": inv.get("raw_extracted_text", ""),
        "translated_text": inv.get("translated_text", ""),
        "review_count": inv.get("review_count", 1)
    }

    reval_res = revalidate_node(current_state)
    merged = {**current_state, **reval_res}
    report_node(merged)

    updated_inv = repo.get_invoice(invoice_id) or {}
    try:
        indexing_agent.index_invoice(invoice_id)
    except Exception as e:
        logger.debug(f"Async Qdrant re-index on revalidate failed: {e}")

    return {
        "invoice_id": invoice_id,
        "status": reval_res.get("processing_status", "COMPLETED"),
        "action": "REVALIDATE",
        "new_recommendation": reval_res.get("recommendation"),
        "discrepancies": reval_res.get("discrepancies", []),
        "review_count": updated_inv.get("review_count", 1),
        "corrections_recorded": submission.corrections
    }
