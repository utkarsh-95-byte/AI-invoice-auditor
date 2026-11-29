"""Invoice audit repository for durable PostgreSQL persistence."""

import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from orchestrator.persistence.database import get_db_manager
from shared.utils.logger import get_logger

logger = get_logger("invoice_repository")

# In-memory storage fallback for unit testing without live PostgreSQL
IN_MEMORY_INVOICES: Dict[str, Dict[str, Any]] = {}
IN_MEMORY_CHECKSUMS: Dict[str, str] = {}
IN_MEMORY_FEEDBACK: List[Dict[str, Any]] = []
IN_MEMORY_DISCREPANCIES: List[Dict[str, Any]] = []
IN_MEMORY_REPORTS: List[Dict[str, Any]] = []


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
                            "SELECT invoice_id, file_path, invoice_number, validation_status, recommendation, processing_status "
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
                                "processing_status": row[5]
                            }
            except Exception as e:
                logger.debug(f"DB query failed: {e}")

        # In-memory fallback
        inv_id = IN_MEMORY_CHECKSUMS.get(checksum)
        if inv_id and inv_id in IN_MEMORY_INVOICES:
            return IN_MEMORY_INVOICES[inv_id]
        return None

    def save_invoice(self, data: Dict[str, Any]) -> str:
        """Insert or update invoice audit master record."""
        raw_id = str(data["invoice_id"])
        invoice_id = self._normalize_uuid(raw_id)
        checksum = data["file_checksum"]

        # Cache in memory (merge with existing record)
        existing_mem = IN_MEMORY_INVOICES.get(raw_id, IN_MEMORY_INVOICES.get(invoice_id, {}))
        record = {**existing_mem, **data, "invoice_id": invoice_id}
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
                                processing_status = EXCLUDED.processing_status,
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
                                   thread_id, processed_at, COALESCE(review_count, 1)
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
                                "discrepancies": self.get_discrepancies(norm_id),
                                "line_items": self.get_line_items(norm_id),
                                "human_feedback_history": self.get_human_feedback(norm_id)
                            }
            except Exception as e:
                logger.debug(f"DB get_invoice error: {e}")

        inv = IN_MEMORY_INVOICES.get(invoice_id) or IN_MEMORY_INVOICES.get(norm_id)
        if inv:
            return {
                **inv,
                "review_count": inv.get("review_count", 1),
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
                                   processing_status, processed_at, COALESCE(review_count, 1)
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
                                "review_count": int(r[10]) if len(r) > 10 and r[10] is not None else 1
                            }
                            for r in cur.fetchall()
                        ]
            except Exception as e:
                logger.debug(f"DB list_invoices error: {e}")

        return list(IN_MEMORY_INVOICES.values())

    def list_pending_reviews(self) -> List[Dict[str, Any]]:
        """List invoices awaiting human review."""
        all_inv = self.list_invoices()
        return [i for i in all_inv if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW"]
