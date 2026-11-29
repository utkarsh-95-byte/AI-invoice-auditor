-- 003_audit_tables.sql
-- Durable Audit Schema owned by Agent Orchestrator

CREATE TABLE IF NOT EXISTS audit.invoice_audit (
    invoice_id UUID PRIMARY KEY,
    file_path VARCHAR(512) NOT NULL,
    extraction_method VARCHAR(64),
    file_checksum VARCHAR(64) UNIQUE NOT NULL,
    raw_extracted_text TEXT,
    invoice_number VARCHAR(64),
    vendor_name TEXT,
    po_number VARCHAR(64),
    invoice_date DATE,
    currency VARCHAR(8),
    total_amount NUMERIC(14, 2),
    tax_amount NUMERIC(14, 2),
    validation_status VARCHAR(32) DEFAULT 'PENDING',
    source_language VARCHAR(32),
    translated_text TEXT,
    translation_confidence NUMERIC(4, 3),
    recommendation VARCHAR(32),
    extracted_raw JSONB,
    thread_id VARCHAR(128),
    processing_status VARCHAR(32) DEFAULT 'RECEIVED',
    error_message TEXT,
    review_count INTEGER DEFAULT 1,
    processed_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit.invoice_line_items (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID REFERENCES audit.invoice_audit(invoice_id) ON DELETE CASCADE,
    line_number INTEGER NOT NULL,
    item_code VARCHAR(64),
    description TEXT,
    quantity NUMERIC(12, 3),
    unit_price NUMERIC(14, 4),
    line_total NUMERIC(14, 2)
);

CREATE TABLE IF NOT EXISTS audit.discrepancies (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID REFERENCES audit.invoice_audit(invoice_id) ON DELETE CASCADE,
    field_name VARCHAR(64) NOT NULL,
    invoice_value TEXT,
    erp_value TEXT,
    deviation_pct NUMERIC(8, 4),
    severity VARCHAR(16) DEFAULT 'WARNING',
    description TEXT,
    detected_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit.human_feedback (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID REFERENCES audit.invoice_audit(invoice_id) ON DELETE CASCADE,
    action VARCHAR(32) NOT NULL, -- APPROVE | REJECT | CORRECT
    field_name VARCHAR(64),
    original_value TEXT,
    corrected_value TEXT,
    corrected_by VARCHAR(128) DEFAULT 'auditor',
    comments TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit.audit_reports (
    id BIGSERIAL PRIMARY KEY,
    invoice_id UUID REFERENCES audit.invoice_audit(invoice_id) ON DELETE CASCADE,
    report_type VARCHAR(16) NOT NULL, -- JSON | HTML
    report_content TEXT NOT NULL,
    file_path VARCHAR(512),
    generated_at TIMESTAMPTZ DEFAULT NOW()
);
