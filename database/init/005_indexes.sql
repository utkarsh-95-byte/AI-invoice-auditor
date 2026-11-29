-- 005_indexes.sql
-- Performance and integrity indexes for AI Invoice Auditor

CREATE INDEX IF NOT EXISTS idx_invoice_audit_checksum ON audit.invoice_audit(file_checksum);
CREATE INDEX IF NOT EXISTS idx_invoice_audit_status ON audit.invoice_audit(processing_status);
CREATE INDEX IF NOT EXISTS idx_invoice_audit_validation ON audit.invoice_audit(validation_status);
CREATE INDEX IF NOT EXISTS idx_invoice_audit_po ON audit.invoice_audit(po_number);
CREATE INDEX IF NOT EXISTS idx_invoice_line_items_inv ON audit.invoice_line_items(invoice_id);
CREATE INDEX IF NOT EXISTS idx_discrepancies_inv ON audit.discrepancies(invoice_id);
CREATE INDEX IF NOT EXISTS idx_human_feedback_inv ON audit.human_feedback(invoice_id);
CREATE INDEX IF NOT EXISTS idx_audit_reports_inv ON audit.audit_reports(invoice_id);

CREATE INDEX IF NOT EXISTS idx_po_vendor ON erp.purchase_orders(vendor_id);
CREATE INDEX IF NOT EXISTS idx_po_lines_po ON erp.po_line_items(po_number);
