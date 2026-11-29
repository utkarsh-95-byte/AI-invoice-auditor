"""Invoice Ingestion and Processing API endpoints."""

import os
import re
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks
from orchestrator.graph.main_graph import invoice_graph
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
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
    """Upload invoice document (PDF, DOCX, image) and trigger audit workflow."""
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

    invoice_id = str(uuid.uuid4())
    thread_id = f"thread-{invoice_id}"
    dest_path = (incoming_dir / f"{invoice_id[:8]}_{safe_name}").resolve()
    if not str(dest_path).startswith(str(incoming_dir)):
        raise HTTPException(status_code=400, detail="Invalid file path.")

    with open(dest_path, "wb") as f:
        f.write(content)
    file_path = str(dest_path)

    # Execute workflow up to interrupt or completion
    initial_state = {
        "invoice_id": invoice_id,
        "file_path": file_path,
        "thread_id": thread_id,
        "processing_status": "QUEUED"
    }

    try:
        config = {"configurable": {"thread_id": thread_id}}
        final_state = invoice_graph.invoke(initial_state, config=config)
        return {
            "invoice_id": invoice_id,
            "thread_id": thread_id,
            "status": final_state.get("processing_status"),
            "is_duplicate": final_state.get("is_duplicate", False),
            "existing_invoice": final_state.get("existing_invoice"),
            "recommendation": final_state.get("recommendation"),
            "discrepancies": final_state.get("discrepancies", []),
            "requires_human_review": final_state.get("requires_human_review", False)
        }
    except Exception as e:
        logger.error(f"Error during invoice processing: {e}")
        return {
            "invoice_id": invoice_id,
            "thread_id": thread_id,
            "status": "PROCESSING",
            "message": "Workflow started. Check status endpoint for updates."
        }


@router.get("")
def list_invoices() -> List[Dict[str, Any]]:
    """List all processed and pending invoices."""
    return repo.list_invoices()


@router.get("/{invoice_id}")
def get_invoice_details(invoice_id: str):
    """Get full audit details for a specific invoice."""
    if not _SAFE_ID_RE.match(invoice_id):
        raise HTTPException(status_code=400, detail="Invalid invoice_id format.")
    inv = repo.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found.")
    feedback = repo.get_human_feedback(invoice_id)
    return {**inv, "human_feedback_history": feedback}
