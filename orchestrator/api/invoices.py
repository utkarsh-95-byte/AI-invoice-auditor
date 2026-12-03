"""Invoice Ingestion and Processing API endpoints."""

import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse

from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from orchestrator.services.invoice_processor import get_invoice_processor
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

router = APIRouter(prefix="/invoices", tags=["Invoices"])
repo = InvoiceRepository()
settings = get_settings()
logger = get_logger("invoices_api")

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _sanitize_upload_filename(raw_name: Optional[str]) -> str:
    base = os.path.basename(raw_name or "")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(".")
    return cleaned or f"invoice_{uuid.uuid4().hex[:8]}.pdf"


@router.post("/upload")
async def upload_invoice(file: UploadFile = File(...)):
    """Upload invoice document (PDF, DOCX, image) and queue asynchronous audit workflow."""
    incoming_dir = Path(settings.incoming_dir).resolve()
    incoming_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _sanitize_upload_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in settings.allowed_extensions_set:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext}'. Allowed: {sorted(settings.allowed_extensions_set)}",
        )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    processor = get_invoice_processor()
    result = processor.submit_upload(
        content=content,
        safe_filename=safe_name,
        incoming_dir=incoming_dir,
    )
    http_status = status.HTTP_200_OK if result.get("is_duplicate") else status.HTTP_202_ACCEPTED
    return JSONResponse(status_code=http_status, content=result)


@router.get("")
def list_invoices() -> List[Dict[str, Any]]:
    """List all processed and pending invoices."""
    return repo.list_invoices()


@router.get("/{invoice_id}/status")
def get_invoice_status(invoice_id: str) -> Dict[str, Any]:
    """Retrieve lightweight asynchronous processing status for polling."""
    if not _SAFE_ID_RE.match(invoice_id):
        raise HTTPException(status_code=400, detail="Invalid invoice_id format.")
    inv = get_invoice_processor().reconcile_if_stale(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found.")
    proc_status = inv.get("processing_status") or "UNKNOWN"
    return {
        "invoice_id": inv.get("invoice_id", invoice_id),
        "job_id": inv.get("invoice_id", invoice_id),
        "thread_id": inv.get("thread_id"),
        "status": proc_status,
        "processing_status": proc_status,
        "validation_status": inv.get("validation_status"),
        "recommendation": inv.get("recommendation"),
        "requires_human_review": proc_status == "AWAITING_REVIEW" or inv.get("recommendation") == "MANUAL_REVIEW",
        "error_message": inv.get("error_message"),
        "discrepancy_count": len(inv.get("discrepancies") or []),
        "processed_at": inv.get("processed_at"),
        "updated_at": inv.get("updated_at"),
    }


@router.get("/{invoice_id}")
def get_invoice_details(invoice_id: str):
    """Get full audit details for a specific invoice."""
    if not _SAFE_ID_RE.match(invoice_id):
        raise HTTPException(status_code=400, detail="Invalid invoice_id format.")
    inv = get_invoice_processor().reconcile_if_stale(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found.")
    feedback = inv.get("human_feedback_history")
    if feedback is None:
        feedback = repo.get_human_feedback(invoice_id)
    return {**inv, "human_feedback_history": feedback}
