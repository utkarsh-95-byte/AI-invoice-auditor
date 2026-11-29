-- 002_erp_tables.sql
-- Master ERP Schema owned by Mock ERP Service

CREATE TABLE IF NOT EXISTS erp.vendors (
    vendor_id VARCHAR(64) PRIMARY KEY,
    vendor_name VARCHAR(255) NOT NULL,
    country_code VARCHAR(8),
    currency VARCHAR(8) NOT NULL DEFAULT 'USD',
    payment_terms VARCHAR(64),
    status VARCHAR(32) DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS erp.sku_master (
    sku_code VARCHAR(64) PRIMARY KEY,
    description TEXT NOT NULL,
    standard_unit_price NUMERIC(14, 4) NOT NULL,
    currency VARCHAR(8) NOT NULL DEFAULT 'USD',
    uom VARCHAR(32) DEFAULT 'EA',
    category VARCHAR(64),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS erp.purchase_orders (
    po_number VARCHAR(64) PRIMARY KEY,
    vendor_id VARCHAR(64) REFERENCES erp.vendors(vendor_id),
    order_date DATE NOT NULL,
    total_amount NUMERIC(14, 2) NOT NULL,
    currency VARCHAR(8) NOT NULL DEFAULT 'USD',
    status VARCHAR(32) DEFAULT 'OPEN',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS erp.po_line_items (
    id BIGSERIAL PRIMARY KEY,
    po_number VARCHAR(64) REFERENCES erp.purchase_orders(po_number),
    line_number INTEGER NOT NULL,
    sku_code VARCHAR(64) REFERENCES erp.sku_master(sku_code),
    description TEXT,
    quantity NUMERIC(12, 3) NOT NULL,
    unit_price NUMERIC(14, 4) NOT NULL,
    line_total NUMERIC(14, 2) NOT NULL,
    CONSTRAINT unique_po_line UNIQUE (po_number, line_number)
);
