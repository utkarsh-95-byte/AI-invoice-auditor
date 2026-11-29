-- 004_seed_erp_data.sql
-- Seed Mock ERP Data for Vendors, SKUs, and Purchase Orders

-- Vendors
INSERT INTO erp.vendors (vendor_id, vendor_name, country_code, currency, payment_terms, status)
VALUES
    ('VEND-001', 'Global Logistics Ltd', 'UK', 'USD', 'Net 30', 'ACTIVE'),
    ('VEND-002', 'BlueOcean Transport Co.', 'USA', 'USD', 'Net 30', 'ACTIVE'),
    ('VEND-003', 'Transporte Ibérico S.A.', 'Spain', 'EUR', 'Net 30', 'ACTIVE'),
    ('VEND-004', 'HafenLogistik GmbH', 'Germany', 'EUR', 'Net 30', 'ACTIVE'),
    ('VEND-005', 'SwiftMove Couriers', 'USA', 'USD', 'Net 30', 'ACTIVE'),
    ('VEND-006', 'OceanFreight Pvt Ltd', 'India', 'INR', 'Net 30', 'ACTIVE')
ON CONFLICT (vendor_id) DO UPDATE SET
    vendor_name = EXCLUDED.vendor_name,
    country_code = EXCLUDED.country_code,
    currency = EXCLUDED.currency,
    payment_terms = EXCLUDED.payment_terms;

-- SKU Master Records
INSERT INTO erp.sku_master (sku_code, description, standard_unit_price, currency, uom, category)
VALUES
    ('SKU-001', 'Pallet Wrapping Film', 12.0000, 'USD', 'roll', 'Packaging'),
    ('SKU-002', 'Industrial Gloves', 3.0000, 'USD', 'pair', 'Safety'),
    ('SKU-003', 'Safety Helmets', 15.0000, 'USD', 'piece', 'Safety'),
    ('SKU-101', 'Container Seals', 1.2500, 'USD', 'piece', 'Logistics'),
    ('SKU-201', 'Cajas de carton', 2.5000, 'EUR', 'box', 'Packaging'),
    ('SKU-202', 'Etiquetas adhesivas', 0.3000, 'EUR', 'label', 'Packaging'),
    ('SKU-301', 'Transportkisten', 25.0000, 'EUR', 'crate', 'Transport'),
    ('SKU-302', 'Sicherheitswesten', 10.0000, 'EUR', 'vest', 'Safety'),
    ('SKU-401', 'Fuel Surcharge', 120.0000, 'USD', 'service', 'Charges'),
    ('SKU-402', 'Express Delivery Boxes', 4.5000, 'USD', 'box', 'Packaging'),
    ('SKU-501', 'Container Transport', 8000.0000, 'INR', 'service', 'Transport')
ON CONFLICT (sku_code) DO UPDATE SET
    description = EXCLUDED.description,
    standard_unit_price = EXCLUDED.standard_unit_price,
    currency = EXCLUDED.currency;

-- Purchase Orders
INSERT INTO erp.purchase_orders (po_number, vendor_id, order_date, total_amount, currency, status)
VALUES
    ('PO-1001', 'VEND-001', '2025-01-15', 1410.00, 'USD', 'OPEN'),
    ('PO-1002', 'VEND-002', '2025-01-15', 250.00, 'USD', 'OPEN'),
    ('PO-1003', 'VEND-003', '2025-01-15', 340.00, 'EUR', 'OPEN'),
    ('PO-1004', 'VEND-004', '2025-01-15', 1600.00, 'EUR', 'OPEN'),
    ('PO-1005', 'VEND-005', '2025-01-15', 232.50, 'USD', 'OPEN'),
    ('PO-1006', 'VEND-006', '2025-01-15', 40000.00, 'INR', 'OPEN')
ON CONFLICT (po_number) DO UPDATE SET
    vendor_id = EXCLUDED.vendor_id,
    total_amount = EXCLUDED.total_amount,
    currency = EXCLUDED.currency;

-- Purchase Order Line Items
DELETE FROM erp.po_line_items WHERE po_number IN ('PO-1001', 'PO-1002', 'PO-1003', 'PO-1004', 'PO-1005', 'PO-1006');
INSERT INTO erp.po_line_items (po_number, line_number, sku_code, description, quantity, unit_price, line_total)
VALUES
    ('PO-1001', 1, 'SKU-001', 'Pallet Wrapping Film', 50.000, 12.0000, 600.00),
    ('PO-1001', 2, 'SKU-002', 'Industrial Gloves', 120.000, 3.0000, 360.00),
    ('PO-1001', 3, 'SKU-003', 'Safety Helmets', 30.000, 15.0000, 450.00),
    ('PO-1002', 1, 'SKU-101', 'Container Seals', 200.000, 1.2500, 250.00),
    ('PO-1003', 1, 'SKU-201', 'Cajas de carton', 100.000, 2.5000, 250.00),
    ('PO-1003', 2, 'SKU-202', 'Etiquetas adhesivas', 300.000, 0.3000, 90.00),
    ('PO-1004', 1, 'SKU-301', 'Transportkisten', 40.000, 25.0000, 1000.00),
    ('PO-1004', 2, 'SKU-302', 'Sicherheitswesten', 60.000, 10.0000, 600.00),
    ('PO-1005', 1, 'SKU-401', 'Fuel Surcharge', 1.000, 120.0000, 120.00),
    ('PO-1005', 2, 'SKU-402', 'Express Delivery Boxes', 25.000, 4.5000, 112.50),
    ('PO-1006', 1, 'SKU-501', 'Container Transport', 5.000, 8000.0000, 40000.00);
