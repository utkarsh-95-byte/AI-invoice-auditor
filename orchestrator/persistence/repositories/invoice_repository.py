"""Invoice audit repository for durable PostgreSQL persistence."""

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from orchestrator.persistence.database import get_db_manager
from shared.utils.logger import get_logger

logger = get_logger("invoice_repository")

# In-memory storage fallback for unit testing without live PostgreSQL
_IN_MEMORY_LOCK = threading.Lock()
IN_MEMORY_INVOICES: Dict[str, Dict[str, Any]] = {}
IN_MEMORY_CHECKSUMS: Dict[str, str] = {}
IN_MEMORY_FEEDBACK: List[Dict[str, Any]] = []
IN_MEMORY_DISCREPANCIES: List[Dict[str, Any]] = []
IN_MEMORY_REPORTS: List[Dict[str, Any]] = []

IN_FLIGHT_STATUSES = (
    "QUEUED",
    "RECEIVED",
    "PROCESSING",
    "MONITORED",
    "EXTRACTED",
    "TRANSLATED",
    "PARSED",
    "DATA_VALIDATED",
    "BUSINESS_VALIDATED",
    "RECOMMENDED",
)


class InvoiceRepository:
    """Authoritative repository for the audit schema."""

    def __init__(self):
        self.db = get_db_manager()

    @staticmethod
    def _normalize_uuid(raw_id: str) -> str:
        """Ensure invoice_id is a valid UUID for PostgreSQL uuid column compatibility."""
        if not raw_id:
            return raw_id
        try:
            return str(uuid.UUID(str(raw_id)))
        except (ValueError, AttributeError):
            return str(uuid.uuid5(uuid.NAMESPACE_DNS, str(raw_id)))

    def get_by_checksum(self, checksum: str) -> Optional[Dict[str, Any]]:
        """Find existing processed invoice by SHA-256 file checksum to prevent duplicates."""
        if not checksum:
            return None

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT invoice_id, file_path, invoice_number, validation_status, "
                            "recommendation, processing_status, thread_id, error_message, processed_at, updated_at "
                            "FROM audit.invoice_audit WHERE file_checksum = %s",
                            (checksum,)
                        )
                        row = cur.fetchone()
                        if row:
                            return {
                                "invoice_id": str(row[0]),
                                "file_path": row[1],
                                "invoice_number": row[2],
                                "validation_status": row[3],
                                "recommendation": row[4],
                                "processing_status": row[5],
                                "thread_id": row[6],
                                "error_message": row[7],
                                "processed_at": str(row[8]) if row[8] else None,
                                "updated_at": str(row[9]) if row[9] else None,
                            }
            except Exception as e:
                logger.debug(f"DB query failed: {e}")

        # In-memory fallback
        with _IN_MEMORY_LOCK:
            inv_id = IN_MEMORY_CHECKSUMS.get(checksum)
            if inv_id and inv_id in IN_MEMORY_INVOICES:
                return dict(IN_MEMORY_INVOICES[inv_id])
        return None

    def get_by_file_path(self, file_path: str) -> Optional[Dict[str, Any]]:
        """Find existing invoice record by source file path."""
        if not file_path:
            return None

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT invoice_id, file_path, file_checksum, processing_status, thread_id "
                            "FROM audit.invoice_audit WHERE file_path = %s ORDER BY processed_at DESC LIMIT 1",
                            (file_path,)
                        )
                        row = cur.fetchone()
                        if row:
                            return {
                                "invoice_id": str(row[0]),
                                "file_path": row[1],
                                "file_checksum": row[2],
                                "processing_status": row[3],
                                "thread_id": row[4],
                            }
            except Exception as e:
                logger.debug(f"DB get_by_file_path failed: {e}")

        with _IN_MEMORY_LOCK:
            for rec in IN_MEMORY_INVOICES.values():
                if rec.get("file_path") == file_path:
                    return dict(rec)
        return None

    def claim_invoice_for_processing(
        self,
        *,
        invoice_id: str,
        file_path: str,
        file_checksum: str,
        thread_id: str,
        allow_retry_failed: bool = True,
    ) -> Tuple[bool, Dict[str, Any]]:
        """
        Atomically claim a file_checksum for processing in PostgreSQL (or in-memory lock).
        Returns (claimed, record):
          - claimed=True: Caller owns processing for record["invoice_id"].
          - claimed=False: Another run already owns or completed this checksum; record is the existing invoice.
        """
        norm_id = self._normalize_uuid(str(invoice_id))
        now_iso = datetime.now(timezone.utc).isoformat()

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO audit.invoice_audit (
                                invoice_id, file_path, file_checksum, thread_id,
                                validation_status, processing_status, review_count,
                                processed_at, updated_at
                            ) VALUES (%s, %s, %s, %s, 'PENDING', 'QUEUED', 1, NOW(), NOW())
                            ON CONFLICT (file_checksum) DO NOTHING
                            RETURNING invoice_id;
                            """,
                            (norm_id, file_path, file_checksum, thread_id),
                        )
                        inserted = cur.fetchone()
                        if inserted:
                            record = {
                                "invoice_id": str(inserted[0]),
                                "file_path": file_path,
                                "file_checksum": file_checksum,
                                "thread_id": thread_id,
                                "validation_status": "PENDING",
                                "processing_status": "QUEUED",
                                "review_count": 1,
                                "error_message": None,
                                "processed_at": now_iso,
                                "updated_at": now_iso,
                            }
                            with _IN_MEMORY_LOCK:
                                IN_MEMORY_INVOICES[norm_id] = record
                                IN_MEMORY_CHECKSUMS[file_checksum] = norm_id
                            return True, record

                        cur.execute(
                            "SELECT invoice_id, processing_status, thread_id "
                            "FROM audit.invoice_audit WHERE file_checksum = %s",
                            (file_checksum,),
                        )
                        existing_row = cur.fetchone()
                        if existing_row:
                            existing_id = str(existing_row[0])
                            existing_status = existing_row[1]
                            if allow_retry_failed and existing_status == "FAILED":
                                cur.execute(
                                    """
                                    UPDATE audit.invoice_audit
                                    SET processing_status = 'QUEUED',
                                        validation_status = 'PENDING',
                                        error_message = NULL,
                                        file_path = %s,
                                        thread_id = %s,
                                        updated_at = NOW()
                                    WHERE invoice_id = %s AND processing_status = 'FAILED'
                                    RETURNING invoice_id;
                                    """,
                                    (file_path, thread_id, existing_id),
                                )
                                retried = cur.fetchone()
                                if retried:
                                    record = {
                                        "invoice_id": existing_id,
                                        "file_path": file_path,
                                        "file_checksum": file_checksum,
                                        "thread_id": thread_id,
                                        "validation_status": "PENDING",
                                        "processing_status": "QUEUED",
                                        "error_message": None,
                                        "updated_at": now_iso,
                                    }
                                    with _IN_MEMORY_LOCK:
                                        IN_MEMORY_INVOICES[existing_id] = {
                                            **IN_MEMORY_INVOICES.get(existing_id, {}),
                                            **record,
                                        }
                                        IN_MEMORY_CHECKSUMS[file_checksum] = existing_id
                                    return True, record

                            existing_full = self.get_invoice(existing_id) or {
                                "invoice_id": existing_id,
                                "processing_status": existing_status,
                                "thread_id": existing_row[2],
                                "file_checksum": file_checksum,
                            }
                            return False, existing_full
            except Exception as e:
                logger.warning(f"Atomic DB claim failed, falling back to in-memory lock: {e}")

        # Atomic in-memory fallback
        with _IN_MEMORY_LOCK:
            existing_id = IN_MEMORY_CHECKSUMS.get(file_checksum)
            if existing_id and existing_id in IN_MEMORY_INVOICES:
                existing = IN_MEMORY_INVOICES[existing_id]
                if allow_retry_failed and existing.get("processing_status") == "FAILED":
                    existing.update({
                        "file_path": file_path,
                        "thread_id": thread_id,
                        "validation_status": "PENDING",
                        "processing_status": "QUEUED",
                        "error_message": None,
                        "updated_at": now_iso,
                    })
                    return True, dict(existing)
                return False, {
                    **existing,
                    "discrepancies": self.get_discrepancies(existing_id),
                    "line_items": self.get_line_items(existing_id),
                    "human_feedback_history": self.get_human_feedback(existing_id),
                }

            record = {
                "invoice_id": norm_id,
                "file_path": file_path,
                "file_checksum": file_checksum,
                "thread_id": thread_id,
                "validation_status": "PENDING",
                "processing_status": "QUEUED",
                "review_count": 1,
                "error_message": None,
                "processed_at": now_iso,
                "updated_at": now_iso,
            }
            IN_MEMORY_INVOICES[norm_id] = record
            if str(invoice_id) != norm_id:
                IN_MEMORY_INVOICES[str(invoice_id)] = record
            if file_checksum:
                IN_MEMORY_CHECKSUMS[file_checksum] = norm_id
            return True, dict(record)

    def update_processing_status(
        self,
        invoice_id: str,
        processing_status: str,
        *,
        error_message: Optional[str] = None,
        validation_status: Optional[str] = None,
        clear_error: bool = False,
    ) -> bool:
        """Update processing_status and timestamp on an already-claimed invoice record."""
        norm_id = self._normalize_uuid(str(invoice_id))
        now_iso = datetime.now(timezone.utc).isoformat()
        updated = False

        with _IN_MEMORY_LOCK:
            mem = IN_MEMORY_INVOICES.get(str(invoice_id)) or IN_MEMORY_INVOICES.get(norm_id)
            if mem is not None:
                mem["processing_status"] = processing_status
                mem["updated_at"] = now_iso
                if validation_status is not None:
                    mem["validation_status"] = validation_status
                if clear_error:
                    mem["error_message"] = None
                elif error_message is not None:
                    mem["error_message"] = error_message
                updated = True

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        if clear_error:
                            cur.execute(
                                """
                                UPDATE audit.invoice_audit
                                SET processing_status = %s,
                                    validation_status = COALESCE(%s, validation_status),
                                    error_message = NULL,
                                    updated_at = NOW()
                                WHERE invoice_id = %s
                                RETURNING invoice_id;
                                """,
                                (processing_status, validation_status, norm_id),
                            )
                        else:
                            cur.execute(
                                """
                                UPDATE audit.invoice_audit
                                SET processing_status = %s,
                                    validation_status = COALESCE(%s, validation_status),
                                    error_message = COALESCE(%s, error_message),
                                    updated_at = NOW()
                                WHERE invoice_id = %s
                                RETURNING invoice_id;
                                """,
                                (processing_status, validation_status, error_message, norm_id),
                            )
                        if cur.fetchone():
                            updated = True
            except Exception as e:
                logger.warning(f"Failed to update processing_status for {invoice_id}: {e}")

        return updated

    def mark_failed(self, invoice_id: str, error_message: str) -> bool:
        """Mark an invoice as FAILED with a bounded error message so it never remains stuck."""
        truncated = (error_message or "Invoice processing failed.")[:1000]
        return self.update_processing_status(
            invoice_id,
            "FAILED",
            error_message=truncated,
            validation_status="FAILED",
        )

    def list_interrupted_invoices(self) -> List[Dict[str, Any]]:
        """Return invoices left in non-terminal in-flight processing statuses."""
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            SELECT invoice_id, file_path, file_checksum, thread_id,
                                   processing_status, processed_at, updated_at
                            FROM audit.invoice_audit
                            WHERE processing_status = ANY(%s)
                            ORDER BY updated_at ASC
                            """,
                            (list(IN_FLIGHT_STATUSES),),
                        )
                        return [
                            {
                                "invoice_id": str(r[0]),
                                "file_path": r[1],
                                "file_checksum": r[2],
                                "thread_id": r[3],
                                "processing_status": r[4],
                                "processed_at": str(r[5]) if r[5] else None,
                                "updated_at": str(r[6]) if r[6] else None,
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.warning(f"Failed to list interrupted invoices: {e}")

        with _IN_MEMORY_LOCK:
            seen = set()
            results = []
            for rec in IN_MEMORY_INVOICES.values():
                inv_id = rec.get("invoice_id")
                if inv_id in seen:
                    continue
                seen.add(inv_id)
                if rec.get("processing_status") in IN_FLIGHT_STATUSES:
                    results.append(dict(rec))
            return results

    def save_invoice(self, data: Dict[str, Any]) -> str:
        """Insert or update invoice audit master record."""
        raw_id = str(data["invoice_id"])
        invoice_id = self._normalize_uuid(raw_id)
        checksum = data["file_checksum"]

        now_iso = datetime.now(timezone.utc).isoformat()
        # Cache in memory (merge with existing record)
        with _IN_MEMORY_LOCK:
            existing_mem = IN_MEMORY_INVOICES.get(raw_id, IN_MEMORY_INVOICES.get(invoice_id, {}))
            record = {**existing_mem, **data, "invoice_id": invoice_id, "updated_at": now_iso}
            record.setdefault("processed_at", now_iso)
            IN_MEMORY_INVOICES[invoice_id] = record
            if raw_id != invoice_id:
                IN_MEMORY_INVOICES[raw_id] = record
            if checksum:
                IN_MEMORY_CHECKSUMS[checksum] = invoice_id

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO audit.invoice_audit (
                                invoice_id, file_path, extraction_method, file_checksum,
                                raw_extracted_text, invoice_number, vendor_name, po_number,
                                invoice_date, currency, total_amount, tax_amount,
                                validation_status, source_language, translated_text,
                                translation_confidence, recommendation, extracted_raw,
                                thread_id, processing_status, error_message, review_count
                            ) VALUES (
                                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                            )
                            ON CONFLICT (invoice_id) DO UPDATE SET
                                extraction_method = COALESCE(NULLIF(EXCLUDED.extraction_method, ''), audit.invoice_audit.extraction_method),
                                invoice_number = COALESCE(EXCLUDED.invoice_number, audit.invoice_audit.invoice_number),
                                vendor_name = COALESCE(EXCLUDED.vendor_name, audit.invoice_audit.vendor_name),
                                po_number = COALESCE(EXCLUDED.po_number, audit.invoice_audit.po_number),
                                total_amount = COALESCE(EXCLUDED.total_amount, audit.invoice_audit.total_amount),
                                tax_amount = COALESCE(EXCLUDED.tax_amount, audit.invoice_audit.tax_amount),
                                currency = COALESCE(EXCLUDED.currency, audit.invoice_audit.currency),
                                invoice_date = COALESCE(EXCLUDED.invoice_date, audit.invoice_audit.invoice_date),
                                raw_extracted_text = COALESCE(NULLIF(EXCLUDED.raw_extracted_text, ''), audit.invoice_audit.raw_extracted_text),
                                translated_text = COALESCE(NULLIF(EXCLUDED.translated_text, ''), audit.invoice_audit.translated_text),
                                source_language = COALESCE(EXCLUDED.source_language, audit.invoice_audit.source_language),
                                translation_confidence = COALESCE(EXCLUDED.translation_confidence, audit.invoice_audit.translation_confidence),
                                validation_status = EXCLUDED.validation_status,
                                recommendation = EXCLUDED.recommendation,
                                thread_id = COALESCE(EXCLUDED.thread_id, audit.invoice_audit.thread_id),
                                processing_status = EXCLUDED.processing_status,
                                error_message = EXCLUDED.error_message,
                                review_count = GREATEST(COALESCE(EXCLUDED.review_count, 1), audit.invoice_audit.review_count),
                                updated_at = NOW();
                        """, (
                            invoice_id,
                            data.get("file_path", ""),
                            data.get("extraction_method", "pdfplumber"),
                            checksum,
                            data.get("raw_extracted_text", ""),
                            data.get("invoice_number"),
                            data.get("vendor_name"),
                            data.get("po_number"),
                            data.get("invoice_date"),
                            data.get("currency", "USD"),
                            data.get("total_amount"),
                            data.get("tax_amount"),
                            data.get("validation_status", "PENDING"),
                            data.get("source_language", "en"),
                            data.get("translated_text"),
                            data.get("translation_confidence", 1.0),
                            data.get("recommendation", "REVIEW"),
                            json.dumps(data.get("extracted_raw") or {}),
                            data.get("thread_id"),
                            data.get("processing_status", "RECEIVED"),
                            data.get("error_message"),
                            data.get("review_count", 1)
                        ))
            except Exception as e:
                logger.warning(f"Failed to persist invoice to PostgreSQL: {e}")

        return invoice_id

    def save_line_items(self, invoice_id: str, line_items: List[Dict[str, Any]]):
        """Save extracted invoice line items."""
        if not line_items:
            return

        norm_id = self._normalize_uuid(invoice_id)
        # Store in memory
        if invoice_id in IN_MEMORY_INVOICES:
            IN_MEMORY_INVOICES[invoice_id]["line_items"] = line_items
        if norm_id in IN_MEMORY_INVOICES:
            IN_MEMORY_INVOICES[norm_id]["line_items"] = line_items

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM audit.invoice_line_items WHERE invoice_id = %s", (norm_id,))
                        for item in line_items:
                            cur.execute("""
                                INSERT INTO audit.invoice_line_items (
                                    invoice_id, line_number, item_code, description,
                                    quantity, unit_price, line_total
                                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """, (
                                norm_id,
                                item.get("line_number"),
                                item.get("item_code"),
                                item.get("description"),
                                item.get("quantity"),
                                item.get("unit_price"),
                                item.get("line_total")
                            ))
            except Exception as e:
                logger.warning(f"Failed to persist line items: {e}")

    def get_line_items(self, invoice_id: str) -> List[Dict[str, Any]]:
        """Retrieve stored line items for an invoice."""
        norm_id = self._normalize_uuid(invoice_id)
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT line_number, item_code, description, quantity, unit_price, line_total
                            FROM audit.invoice_line_items
                            WHERE invoice_id = %s
                            ORDER BY line_number ASC
                        """, (norm_id,))
                        return [
                            {
                                "line_number": r[0],
                                "item_code": r[1],
                                "description": r[2],
                                "quantity": float(r[3]) if r[3] is not None else 0.0,
                                "unit_price": float(r[4]) if r[4] is not None else 0.0,
                                "line_total": float(r[5]) if r[5] is not None else 0.0
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.debug(f"DB get_line_items error: {e}")

        inv = IN_MEMORY_INVOICES.get(invoice_id) or IN_MEMORY_INVOICES.get(norm_id, {})
        return inv.get("line_items", [])

    def save_discrepancies(self, invoice_id: str, discrepancies: List[Dict[str, Any]]):
        """Save identified discrepancies."""
        norm_id = self._normalize_uuid(invoice_id)
        global IN_MEMORY_DISCREPANCIES
        IN_MEMORY_DISCREPANCIES = [d for d in IN_MEMORY_DISCREPANCIES if d.get("invoice_id") not in (invoice_id, norm_id)]
        for d in discrepancies:
            IN_MEMORY_DISCREPANCIES.append({"invoice_id": invoice_id, **d})

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM audit.discrepancies WHERE invoice_id = %s", (norm_id,))
                        for d in discrepancies:
                            cur.execute("""
                                INSERT INTO audit.discrepancies (
                                    invoice_id, field_name, invoice_value, erp_value,
                                    deviation_pct, severity, description
                                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """, (
                                norm_id,
                                d.get("field_name"),
                                str(d.get("invoice_value")),
                                str(d.get("erp_value")),
                                d.get("deviation_pct", 0.0),
                                d.get("severity", "WARNING"),
                                d.get("description", "")
                            ))
            except Exception as e:
                logger.warning(f"Failed to persist discrepancies: {e}")

    def get_discrepancies(self, invoice_id: str) -> List[Dict[str, Any]]:
        """Retrieve stored discrepancies for an invoice."""
        norm_id = self._normalize_uuid(invoice_id)
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT field_name, invoice_value, erp_value, deviation_pct, severity, description
                            FROM audit.discrepancies
                            WHERE invoice_id = %s
                            ORDER BY id ASC
                        """, (norm_id,))
                        return [
                            {
                                "field_name": r[0],
                                "invoice_value": r[1],
                                "erp_value": r[2],
                                "deviation_pct": float(r[3]) if r[3] is not None else 0.0,
                                "severity": r[4],
                                "description": r[5]
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.debug(f"DB get_discrepancies error: {e}")

        return [d for d in IN_MEMORY_DISCREPANCIES if d.get("invoice_id") in (invoice_id, norm_id)]

    def save_human_feedback(
        self,
        invoice_id: str,
        action: str,
        field_name: Optional[str] = None,
        original_value: Optional[str] = None,
        corrected_value: Optional[str] = None,
        corrected_by: str = "auditor",
        comments: Optional[str] = None
    ) -> int:
        """
        Record a human feedback entry.
        CRITICAL RULE: Always an INSERT, never overwrite original extracted values.
        """
        norm_id = self._normalize_uuid(invoice_id)
        feedback_entry = {
            "id": len(IN_MEMORY_FEEDBACK) + 1,
            "invoice_id": invoice_id,
            "action": action,
            "field_name": field_name,
            "original_value": original_value,
            "corrected_value": corrected_value,
            "corrected_by": corrected_by,
            "comments": comments,
            "created_at": datetime.utcnow().isoformat()
        }
        IN_MEMORY_FEEDBACK.append(feedback_entry)

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO audit.human_feedback (
                                invoice_id, action, field_name, original_value,
                                corrected_value, corrected_by, comments
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                            RETURNING id;
                        """, (
                            norm_id, action, field_name, original_value,
                            corrected_value, corrected_by, comments
                        ))
                        row = cur.fetchone()
                        if row:
                            return row[0]
            except Exception as e:
                logger.warning(f"Failed to persist human feedback: {e}")

        return feedback_entry["id"]

    def get_human_feedback(self, invoice_id: str) -> List[Dict[str, Any]]:
        """Retrieve all human feedback entries for an invoice."""
        norm_id = self._normalize_uuid(invoice_id)
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT id, invoice_id, action, field_name, original_value,
                                   corrected_value, corrected_by, comments, created_at
                            FROM audit.human_feedback
                            WHERE invoice_id = %s
                            ORDER BY created_at ASC
                        """, (norm_id,))
                        return [
                            {
                                "id": r[0],
                                "invoice_id": str(r[1]),
                                "action": r[2],
                                "field_name": r[3],
                                "original_value": r[4],
                                "corrected_value": r[5],
                                "corrected_by": r[6],
                                "comments": r[7],
                                "created_at": str(r[8])
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.debug(f"DB feedback fetch error: {e}")

        return [f for f in IN_MEMORY_FEEDBACK if f["invoice_id"] in (invoice_id, norm_id)]

    def save_report(self, invoice_id: str, report_type: str, report_content: str, file_path: Optional[str] = None):
        """Save final audit report."""
        norm_id = self._normalize_uuid(invoice_id)
        IN_MEMORY_REPORTS.append({
            "invoice_id": invoice_id,
            "report_type": report_type,
            "report_content": report_content,
            "file_path": file_path
        })
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO audit.audit_reports (invoice_id, report_type, report_content, file_path)
                            VALUES (%s, %s, %s, %s)
                        """, (norm_id, report_type, report_content, file_path))
            except Exception as e:
                logger.warning(f"Failed to persist audit report: {e}")

    def increment_review_count(self, invoice_id: str) -> int:
        """Increment the review revision count for an invoice (e.g., Round 1 -> 2 -> 3)."""
        norm_id = self._normalize_uuid(invoice_id)
        new_count = 2
        if invoice_id in IN_MEMORY_INVOICES:
            current = IN_MEMORY_INVOICES[invoice_id].get("review_count", 1)
            new_count = current + 1
            IN_MEMORY_INVOICES[invoice_id]["review_count"] = new_count
        if norm_id in IN_MEMORY_INVOICES:
            IN_MEMORY_INVOICES[norm_id]["review_count"] = new_count

        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            UPDATE audit.invoice_audit
                            SET review_count = COALESCE(review_count, 1) + 1,
                                updated_at = NOW()
                            WHERE invoice_id = %s
                            RETURNING review_count;
                        """, (norm_id,))
                        row = cur.fetchone()
                        if row:
                            new_count = int(row[0])
            except Exception as e:
                logger.warning(f"Failed to increment review count: {e}")

        return new_count

    def get_invoice(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve full invoice record with discrepancies, line items, and audit trail."""
        norm_id = self._normalize_uuid(invoice_id)
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT invoice_id, file_path, invoice_number, vendor_name,
                                   po_number, invoice_date, currency, total_amount, tax_amount,
                                   validation_status, recommendation, processing_status,
                                   raw_extracted_text, translated_text, translation_confidence,
                                   thread_id, processed_at, COALESCE(review_count, 1),
                                   file_checksum, extraction_method, source_language,
                                   error_message, updated_at
                            FROM audit.invoice_audit
                            WHERE invoice_id = %s
                        """, (norm_id,))
                        row = cur.fetchone()
                        if row:
                            return {
                                "invoice_id": str(row[0]),
                                "file_path": row[1],
                                "invoice_number": row[2],
                                "vendor_name": row[3],
                                "po_number": row[4],
                                "invoice_date": str(row[5]) if row[5] else None,
                                "currency": row[6],
                                "total_amount": float(row[7]) if row[7] is not None else None,
                                "tax_amount": float(row[8]) if row[8] is not None else None,
                                "validation_status": row[9],
                                "recommendation": row[10],
                                "processing_status": row[11],
                                "raw_extracted_text": row[12],
                                "translated_text": row[13],
                                "translation_confidence": float(row[14]) if row[14] is not None else 1.0,
                                "thread_id": row[15],
                                "processed_at": str(row[16]) if row[16] else None,
                                "review_count": int(row[17]) if len(row) > 17 and row[17] is not None else 1,
                                "file_checksum": row[18],
                                "extraction_method": row[19],
                                "source_language": row[20] or "en",
                                "error_message": row[21],
                                "updated_at": str(row[22]) if row[22] else None,
                                "discrepancies": self.get_discrepancies(norm_id),
                                "line_items": self.get_line_items(norm_id),
                                "human_feedback_history": self.get_human_feedback(norm_id)
                            }
            except Exception as e:
                logger.debug(f"DB get_invoice error: {e}")

        with _IN_MEMORY_LOCK:
            inv = IN_MEMORY_INVOICES.get(invoice_id) or IN_MEMORY_INVOICES.get(norm_id)
            inv_copy = dict(inv) if inv else None
        if inv_copy:
            return {
                **inv_copy,
                "review_count": inv_copy.get("review_count", 1),
                "discrepancies": self.get_discrepancies(invoice_id),
                "line_items": self.get_line_items(invoice_id),
                "human_feedback_history": self.get_human_feedback(invoice_id)
            }
        return None

    def list_invoices(self) -> List[Dict[str, Any]]:
        """List all invoices in audit trail with review round information."""
        if self.db.check_connection():
            try:
                with self.db.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT invoice_id, invoice_number, vendor_name, po_number,
                                   total_amount, currency, validation_status, recommendation,
                                   processing_status, processed_at, COALESCE(review_count, 1),
                                   error_message, thread_id, updated_at
                            FROM audit.invoice_audit
                            ORDER BY processed_at DESC
                        """)
                        return [
                            {
                                "invoice_id": str(r[0]),
                                "invoice_number": r[1],
                                "vendor_name": r[2],
                                "po_number": r[3],
                                "total_amount": float(r[4]) if r[4] is not None else None,
                                "currency": r[5],
                                "validation_status": r[6],
                                "recommendation": r[7],
                                "processing_status": r[8],
                                "processed_at": str(r[9]) if r[9] else None,
                                "review_count": int(r[10]) if len(r) > 10 and r[10] is not None else 1,
                                "error_message": r[11],
                                "thread_id": r[12],
                                "updated_at": str(r[13]) if r[13] else None,
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.debug(f"DB list_invoices error: {e}")

        with _IN_MEMORY_LOCK:
            seen = set()
            unique_records = []
            for rec in IN_MEMORY_INVOICES.values():
                inv_id = rec.get("invoice_id")
                if inv_id in seen:
                    continue
                seen.add(inv_id)
                unique_records.append(dict(rec))
            return unique_records

    def list_pending_reviews(self) -> List[Dict[str, Any]]:
        """List invoices awaiting human review."""
        all_inv = self.list_invoices()
        return [i for i in all_inv if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW"]
