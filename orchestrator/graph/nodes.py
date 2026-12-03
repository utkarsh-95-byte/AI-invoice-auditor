"""LangGraph nodes for Invoice Processing Workflow."""

import hashlib
import json
import os
import uuid
from typing import Any, Dict

from langgraph.types import interrupt

from observability.langfuse import get_tracker
from orchestrator.clients.a2a_client import A2AClient
from orchestrator.clients.mcp_client import MCPClient
from orchestrator.graph.rag_graph.indexing import IndexingAgent
from orchestrator.graph.state import InvoiceGraphState
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("invoice_nodes")

mcp_client = MCPClient()
a2a_client = A2AClient()
repo = InvoiceRepository()
indexing_agent = IndexingAgent()
settings = get_settings()
tracker = get_tracker()


def monitor_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 1: Invoice Monitor Agent - Detects file, computes checksum, checks duplicates."""
    file_path = state["file_path"]
    invoice_id = state.get("invoice_id") or str(uuid.uuid4())

    tracker.trace_event("monitor_start", {"file_path": file_path, "invoice_id": invoice_id})

    # Calculate checksum using Document MCP
    res = mcp_client.call_tool(
        server_name="document",
        tool_name="calculate_file_checksum",
        arguments={"file_path": file_path}
    )
    checksum = res.get("checksum", "")
    if not checksum and os.path.exists(file_path):
        try:
            with open(file_path, "rb") as f:
                checksum = hashlib.sha256(f.read()).hexdigest()
        except Exception as e:
            logger.warning(f"Failed local checksum fallback: {e}")

    # Duplicate detection against PostgreSQL audit trail
    if checksum:
        existing = repo.get_by_checksum(checksum)
        if existing:
            existing_norm = InvoiceRepository._normalize_uuid(str(existing.get("invoice_id", "")))
            current_norm = InvoiceRepository._normalize_uuid(str(invoice_id))
            if existing_norm != current_norm:
                full_existing = repo.get_invoice(existing.get("invoice_id")) or existing
                logger.info(f"Duplicate invoice detected for checksum {checksum}: {full_existing.get('invoice_number')}")
                return {
                    "invoice_id": invoice_id,
                    "file_checksum": checksum,
                    "is_duplicate": True,
                    "existing_invoice": full_existing,
                    "processing_status": "SKIPPED_DUPLICATE",
                    "error_message": f"Invoice already audited (ID: {full_existing.get('invoice_id')})"
                }

    # Detect document type
    doc_res = mcp_client.call_tool(
        server_name="document",
        tool_name="detect_document_type",
        arguments={"file_path": file_path}
    )

    repo.update_processing_status(invoice_id, "MONITORED")

    return {
        "invoice_id": invoice_id,
        "file_checksum": checksum,
        "is_duplicate": False,
        "doc_type": doc_res.get("doc_type", "unknown"),
        "extraction_method": doc_res.get("strategy", "pdfplumber"),
        "processing_status": "MONITORED"
    }


def extractor_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 2: Extractor Agent - Extract raw text from PDF, DOCX, or images with OCR."""
    if state.get("is_duplicate"):
        return {}

    file_path = state["file_path"]
    doc_type = state.get("doc_type", "pdf")

    tracker.trace_event("extractor_start", {"file_path": file_path, "doc_type": doc_type})

    if doc_type == "pdf":
        res = mcp_client.call_tool("document", "extract_pdf_text", {"file_path": file_path})
    elif doc_type == "docx":
        res = mcp_client.call_tool("document", "extract_docx_text", {"file_path": file_path})
    else:
        res = mcp_client.call_tool("document", "perform_ocr", {"file_path": file_path})

    raw_text = res.get("extracted_text", "")
    method = res.get("method", "pdfplumber")

    repo.update_processing_status(state["invoice_id"], "EXTRACTED")

    return {
        "raw_extracted_text": raw_text,
        "extraction_method": method,
        "processing_status": "EXTRACTED"
    }


def translation_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 3: Translation Agent (Google ADK + A2A) - Multilingual detection & translation."""
    if state.get("is_duplicate"):
        return {}

    raw_text = state.get("raw_extracted_text", "")

    tracker.trace_event("translation_start", {"invoice_id": state["invoice_id"]})

    # Invoke Translation Agent via A2A Protocol
    res = a2a_client.send_task(
        agent_name="translation-agent",
        task_id=f"trans-{state['invoice_id']}",
        params={"text": raw_text, "source_language": "auto"}
    )

    translated_text = res.get("translated_text", raw_text)
    src_lang = res.get("source_language", "en")
    confidence = float(res.get("confidence", 1.0))

    repo.update_processing_status(state["invoice_id"], "TRANSLATED")

    return {
        "source_language": src_lang,
        "translated_text": translated_text,
        "translation_confidence": confidence,
        "processing_status": "TRANSLATED"
    }


def parsing_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 2B: Parsing & Value Mapping - Run hybrid parsing on translated/English text."""
    if state.get("is_duplicate"):
        return {}

    text_to_parse = state.get("translated_text") or state.get("raw_extracted_text", "")

    tracker.trace_event("parsing_start", {"invoice_id": state["invoice_id"]})

    # Parse structured fields from the English/translated text using Document MCP hybrid parser
    parsed = mcp_client.call_tool("document", "parse_invoice_fields", {"raw_text": text_to_parse})

    # Translate line item descriptions only if still non-ASCII or source text was not already translated
    line_items = parsed.get("line_items", [])
    src_lang = state.get("source_language", "en")
    already_translated = bool(state.get("translated_text")) and float(state.get("translation_confidence", 1.0)) > 0.5
    for item in line_items:
        desc = item.get("description", "").strip()
        if not desc:
            continue
        has_non_ascii = any(ord(c) > 127 for c in desc)
        if has_non_ascii or (src_lang != "en" and not already_translated):
            try:
                trans_res = mcp_client.call_tool(
                    "translation",
                    "translate_to_english",
                    {"text": desc, "source_language": src_lang}
                )
                if trans_res and trans_res.get("translated_text"):
                    item["description"] = trans_res["translated_text"].strip()
            except Exception as e:
                logger.debug(f"Failed to translate line item description '{desc}': {e}")

    repo.update_processing_status(state["invoice_id"], "PARSED")

    return {
        "extracted_data": parsed,
        "processing_status": "PARSED"
    }


def data_validation_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 4: Invoice Data Validation Agent - Completeness & arithmetic line checks."""
    if state.get("is_duplicate"):
        return {}

    extracted = state.get("extracted_data", {})

    tracker.trace_event("data_validation_start", {"invoice_id": state["invoice_id"]})

    # Validate required fields
    req_res = mcp_client.call_tool("validation", "check_required_fields", {"invoice_data": extracted})

    # Validate totals
    total_res = mcp_client.call_tool("validation", "validate_invoice_totals", {"invoice_data": extracted})

    # Validate tax
    tax_res = mcp_client.call_tool("validation", "validate_tax_calculation", {"invoice_data": extracted})

    is_valid = req_res.get("is_complete", False) and total_res.get("matches", True) and tax_res.get("tax_valid", True)

    validation_result = {
        "is_valid": is_valid,
        "missing_fields": req_res.get("missing_fields", []),
        "totals_matched": total_res.get("matches", True),
        "stated_total": total_res.get("stated_total", 0.0),
        "calculated_total": total_res.get("calculated_total", 0.0),
        "tax_valid": tax_res.get("tax_valid", True)
    }

    repo.update_processing_status(state["invoice_id"], "DATA_VALIDATED")

    return {
        "data_validation": validation_result,
        "processing_status": "DATA_VALIDATED"
    }


def business_validation_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 5: Business Validation Agent (Google ADK + A2A) - Compare against ERP records."""
    if state.get("is_duplicate"):
        return {}

    extracted = state.get("extracted_data", {})

    tracker.trace_event("business_validation_start", {"invoice_id": state["invoice_id"]})

    # Invoke Business Validation Agent via A2A Protocol
    res = a2a_client.send_task(
        agent_name="business-validation-agent",
        task_id=f"bizval-{state['invoice_id']}",
        params={"invoice_data": extracted}
    )

    discrepancies = res.get("discrepancies", [])

    repo.update_processing_status(state["invoice_id"], "BUSINESS_VALIDATED")

    return {
        "business_validation": res,
        "discrepancies": discrepancies,
        "processing_status": "BUSINESS_VALIDATED"
    }


def recommendation_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Agent 6: Reporting Agent (Google ADK + A2A) - Formulation of recommendation."""
    if state.get("is_duplicate"):
        return {}

    data_val = state.get("data_validation", {})
    discrepancies = state.get("discrepancies", [])
    confidence = state.get("translation_confidence", 1.0)
    extracted = state.get("extracted_data", {})

    report_payload = {
        "invoice_id": state["invoice_id"],
        "invoice_number": extracted.get("invoice_number"),
        "vendor_name": extracted.get("vendor_name"),
        "po_number": extracted.get("po_number"),
        "total_amount": extracted.get("total_amount"),
        "currency": extracted.get("currency", "USD"),
        "source_language": state.get("source_language", "en"),
        "translation_confidence": confidence,
        "discrepancies": discrepancies,
        "missing_fields": data_val.get("missing_fields", [])
    }

    tracker.trace_event("recommendation_start", {"invoice_id": state["invoice_id"]})

    # Invoke Reporting Agent via A2A Protocol
    res = a2a_client.send_task(
        agent_name="reporting-agent",
        task_id=f"report-{state['invoice_id']}",
        params={"report_data": report_payload}
    )

    rec = res.get("recommendation", "MANUAL_REVIEW")
    requires_review = rec == "MANUAL_REVIEW"
    json_report = res.get("json_report", "{}")
    html_report = res.get("html_report", "")

    # Save reports immediately to disk and database so they are available anytime
    reports_dir = settings.reports_dir
    try:
        os.makedirs(reports_dir, exist_ok=True)
    except (PermissionError, OSError):
        reports_dir = "/tmp/storage/reports"
        os.makedirs(reports_dir, exist_ok=True)
    json_path = os.path.join(reports_dir, f"{state['invoice_id']}_report.json")
    html_path = os.path.join(reports_dir, f"{state['invoice_id']}_report.html")
    try:
        with open(json_path, "w", encoding="utf-8") as f:
            f.write(json_report)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_report)
    except Exception as e:
        logger.warning(f"Failed to write report files: {e}")
    # 1. If flagged for human review, persist master invoice first so foreign keys are satisfied
    if requires_review:
        repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state.get("file_path", ""),
            "extraction_method": state.get("extraction_method", "pdfplumber"),
            "file_checksum": state.get("file_checksum", ""),
            "raw_extracted_text": state.get("raw_extracted_text", ""),
            "invoice_number": extracted.get("invoice_number"),
            "vendor_name": extracted.get("vendor_name"),
            "po_number": extracted.get("po_number"),
            "invoice_date": extracted.get("invoice_date"),
            "currency": extracted.get("currency", "USD"),
            "total_amount": extracted.get("total_amount"),
            "tax_amount": extracted.get("tax_amount"),
            "validation_status": "REVIEW",
            "source_language": state.get("source_language", "en"),
            "translated_text": state.get("translated_text"),
            "translation_confidence": confidence,
            "recommendation": "MANUAL_REVIEW",
            "thread_id": state.get("thread_id"),
            "processing_status": "AWAITING_REVIEW",
            "error_message": None,
            "review_count": 1
        })
        repo.save_discrepancies(state["invoice_id"], discrepancies)
        repo.save_line_items(state["invoice_id"], extracted.get("line_items", []))
        try:
            indexing_agent.index_invoice(state["invoice_id"])
        except Exception as e:
            logger.debug(f"Async Qdrant index on review routing failed: {e}")

    # 2. Save reports to disk and database
    repo.save_report(state["invoice_id"], "JSON", json_report, json_path)
    repo.save_report(state["invoice_id"], "HTML", html_report, html_path)

    return {
        "recommendation": rec,
        "recommendation_reason": res.get("recommendation_reason", ""),
        "requires_human_review": requires_review,
        "final_report_json": res.get("json_report", "{}"),
        "final_report_html": res.get("html_report", ""),
        "review_count": 1,
        "processing_status": "AWAITING_REVIEW" if requires_review else "RECOMMENDED"
    }


def human_review_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Human-in-the-Loop interrupt and feedback capture."""
    if state.get("is_duplicate"):
        return {}

    # LangGraph interrupt - pauses workflow awaiting auditor decision
    feedback = interrupt({
        "invoice_id": state["invoice_id"],
        "recommendation": state.get("recommendation"),
        "discrepancies": state.get("discrepancies", []),
        "extracted_data": state.get("extracted_data", {}),
        "review_count": state.get("review_count", 1)
    })

    return {
        "human_feedback": feedback,
        "processing_status": "FEEDBACK_RECEIVED"
    }


def revalidate_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Process auditor decision: APPROVE, REJECT, or REVALIDATE."""
    feedback = state.get("human_feedback") or {}
    action = (feedback.get("action") or "APPROVE").upper()
    corrections = feedback.get("corrections", {})
    invoice_id = state["invoice_id"]
    current_review_count = state.get("review_count", 1)

    tracker.trace_event("revalidate_start", {"invoice_id": invoice_id, "action": action})

    # Record feedback permanently in audit.human_feedback without modifying raw extraction
    for field, new_val in corrections.items():
        if field == "line_items":
            orig_val = json.dumps(state.get("extracted_data", {}).get("line_items", []))
            corr_val = json.dumps(new_val)
        else:
            orig_val = str(state.get("extracted_data", {}).get(field, ""))
            corr_val = str(new_val)
        repo.save_human_feedback(
            invoice_id=invoice_id,
            action=action,
            field_name=field,
            original_value=orig_val,
            corrected_value=corr_val,
            corrected_by=feedback.get("corrected_by", "auditor"),
            comments=feedback.get("comments")
        )

    # 1. Action: APPROVE - Accept without further validation
    if action == "APPROVE":
        effective_data = {**state.get("extracted_data", {}), **corrections}
        return {
            "extracted_data": effective_data,
            "discrepancies": [],
            "recommendation": "APPROVE",
            "recommendation_reason": f"Approved by human auditor: {feedback.get('comments', 'Accepted without further validation.')}",
            "revalidation_performed": False,
            "processing_status": "COMPLETED",
            "review_count": current_review_count
        }

    # 2. Action: REJECT - Reject without further validation
    if action == "REJECT":
        return {
            "recommendation": "REJECT",
            "recommendation_reason": f"Rejected by human auditor: {feedback.get('comments', 'Auditor rejected invoice.')}",
            "revalidation_performed": False,
            "processing_status": "REJECTED",
            "review_count": current_review_count
        }

    # 3. Action: REVALIDATE - User submits edits to revalidate against ERP
    effective_data = {**state.get("extracted_data", {}), **corrections}
    if "line_items" in corrections:
        effective_data["line_items"] = corrections["line_items"]
        repo.save_line_items(invoice_id, corrections["line_items"])

    # Validate that all required fields have non-empty values
    required_fields = ["invoice_number", "vendor_name", "po_number", "invoice_date", "total_amount", "currency"]
    missing_required = []
    for f in required_fields:
        val = effective_data.get(f)
        if val is None or str(val).strip() == "":
            missing_required.append(f)

    if missing_required:
        return {
            "error_message": f"Cannot revalidate: missing required field(s): {', '.join(missing_required)}",
            "recommendation": "MANUAL_REVIEW",
            "recommendation_reason": f"Revalidation blocked: missing required values for {', '.join(missing_required)}.",
            "requires_human_review": True,
            "processing_status": "AWAITING_REVIEW",
            "review_count": current_review_count
        }

    # Increment review count (e.g. Round 1 -> 2 -> 3)
    new_count = repo.increment_review_count(invoice_id)

    # Re-run business validation with effective values
    res = a2a_client.send_task(
        agent_name="business-validation-agent",
        task_id=f"reval-{invoice_id}-{new_count}",
        params={"invoice_data": effective_data}
    )

    remaining_discrepancies = res.get("discrepancies", [])
    if len(remaining_discrepancies) == 0:
        rec = "APPROVE"
        reason = f"Revalidated successfully in Review Round {new_count}: All corrections matched ERP records."
        status = "COMPLETED"
    else:
        rec = "MANUAL_REVIEW"
        reason = f"Review Round {new_count}: {len(remaining_discrepancies)} discrepancy(ies) remain after corrections."
        status = "AWAITING_REVIEW"

    # Save updated discrepancies and line items
    repo.save_discrepancies(invoice_id, remaining_discrepancies)
    if "line_items" in effective_data:
        repo.save_line_items(invoice_id, effective_data["line_items"])

    return {
        "extracted_data": effective_data,
        "discrepancies": remaining_discrepancies,
        "recommendation": rec,
        "recommendation_reason": reason,
        "revalidation_performed": True,
        "processing_status": status,
        "review_count": new_count
    }


def report_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Persist final audit results to PostgreSQL and disk."""
    if state.get("is_duplicate"):
        return {}

    invoice_id = state["invoice_id"]
    extracted = state.get("extracted_data", {})
    rec = state.get("recommendation", "MANUAL_REVIEW")

    tracker.trace_event("report_persist_start", {"invoice_id": invoice_id, "recommendation": rec})

    # 1. Save master invoice record to PostgreSQL
    repo.save_invoice({
        "invoice_id": invoice_id,
        "file_path": state.get("file_path", ""),
        "extraction_method": state.get("extraction_method", "pdfplumber"),
        "file_checksum": state.get("file_checksum", ""),
        "raw_extracted_text": state.get("raw_extracted_text", ""),
        "invoice_number": extracted.get("invoice_number"),
        "vendor_name": extracted.get("vendor_name"),
        "po_number": extracted.get("po_number"),
        "invoice_date": extracted.get("invoice_date"),
        "currency": extracted.get("currency", "USD"),
        "total_amount": extracted.get("total_amount"),
        "tax_amount": extracted.get("tax_amount"),
        "validation_status": "PASSED" if rec == "APPROVE" else ("FAILED" if rec == "REJECT" else "REVIEW"),
        "source_language": state.get("source_language", "en"),
        "translated_text": state.get("translated_text"),
        "translation_confidence": state.get("translation_confidence", 1.0),
        "recommendation": rec,
        "thread_id": state.get("thread_id"),
        "processing_status": state.get("processing_status", "COMPLETED"),
        "error_message": None,
        "review_count": state.get("review_count", 1)
    })

    # 2. Save line items
    repo.save_line_items(invoice_id, extracted.get("line_items", []))

    # 3. Save discrepancies
    repo.save_discrepancies(invoice_id, state.get("discrepancies", []))

    # 4. Save JSON and HTML reports
    json_report = state.get("final_report_json")
    html_report = state.get("final_report_html")

    # If report is missing or recommendation changed (e.g. human approval/rejection), regenerate
    needs_generation = not html_report or not json_report or json_report == "{}"
    if json_report and json_report != "{}":
        try:
            import json
            parsed_rep = json.loads(json_report)
            if parsed_rep.get("recommendation") != rec:
                needs_generation = True
        except Exception:
            needs_generation = True

    if needs_generation:
        try:
            from mcp_servers.reporting_audit_mcp.server import generate_html_report, generate_json_report
            rep_payload = {
                "invoice_id": invoice_id,
                "invoice_number": extracted.get("invoice_number"),
                "vendor_name": extracted.get("vendor_name"),
                "po_number": extracted.get("po_number"),
                "invoice_date": extracted.get("invoice_date"),
                "total_amount": extracted.get("total_amount"),
                "currency": extracted.get("currency", "USD"),
                "source_language": state.get("source_language", "en"),
                "translation_confidence": state.get("translation_confidence", 1.0),
                "discrepancies": state.get("discrepancies", []),
                "missing_fields": [],
                "recommendation": rec,
                "recommendation_reason": state.get("recommendation_reason", "")
            }
            html_res = generate_html_report(rep_payload)
            html_report = html_res.get("html_report", "")
            json_res = generate_json_report(rep_payload)
            json_report = json_res.get("json_report", "{}")
        except Exception as e:
            logger.warning(f"Failed to generate reports in report_node fallback: {e}")

    # Save to disk
    reports_dir = settings.reports_dir
    try:
        os.makedirs(reports_dir, exist_ok=True)
    except (PermissionError, OSError):
        reports_dir = "/tmp/storage/reports"
        os.makedirs(reports_dir, exist_ok=True)
    json_path = os.path.join(reports_dir, f"{invoice_id}_report.json")
    html_path = os.path.join(reports_dir, f"{invoice_id}_report.html")

    if json_report:
        with open(json_path, "w", encoding="utf-8") as f:
            f.write(json_report)
        repo.save_report(invoice_id, "JSON", json_report, json_path)

    if html_report:
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_report)
        repo.save_report(invoice_id, "HTML", html_report, html_path)

    final_status = "REJECTED" if rec == "REJECT" else "COMPLETED"
    return {
        "processing_status": final_status
    }


def indexing_node(state: InvoiceGraphState) -> Dict[str, Any]:
    """Trigger Qdrant vector indexing."""
    if state.get("is_duplicate"):
        return {}

    invoice_id = state["invoice_id"]
    raw_text = state.get("raw_extracted_text", "")
    report_json = state.get("final_report_json", "")

    tracker.trace_event("indexing_start", {"invoice_id": invoice_id})
    res = indexing_agent.index_invoice(invoice_id, raw_text, report_json)

    return {
        "indexing_status": res.get("status", "INDEXED")
    }
