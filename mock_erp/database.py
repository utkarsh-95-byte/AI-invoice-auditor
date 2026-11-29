"""Mock ERP Database access layer."""

import os
from typing import Optional, Dict, Any, List
from datetime import date
from shared.utils.logger import get_logger

logger = get_logger("mock_erp_database")

# Standalone fallback seed data for tests and offline execution
FALLBACK_VENDORS = {
    "VEND-001": {
        "vendor_id": "VEND-001",
        "vendor_name": "Global Logistics Ltd",
        "country_code": "UK",
        "currency": "USD",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    },
    "VEND-002": {
        "vendor_id": "VEND-002",
        "vendor_name": "BlueOcean Transport Co.",
        "country_code": "USA",
        "currency": "USD",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    },
    "VEND-003": {
        "vendor_id": "VEND-003",
        "vendor_name": "Transporte Ibérico S.A.",
        "country_code": "ES",
        "currency": "EUR",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    },
    "VEND-004": {
        "vendor_id": "VEND-004",
        "vendor_name": "HafenLogistik GmbH",
        "country_code": "DE",
        "currency": "EUR",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    },
    "VEND-005": {
        "vendor_id": "VEND-005",
        "vendor_name": "SwiftMove Couriers",
        "country_code": "USA",
        "currency": "USD",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    },
    "VEND-006": {
        "vendor_id": "VEND-006",
        "vendor_name": "OceanFreight Pvt Ltd",
        "country_code": "IN",
        "currency": "INR",
        "payment_terms": "Net 30",
        "status": "ACTIVE"
    }
}

FALLBACK_SKUS = {
    "SKU-001": {
        "sku_code": "SKU-001",
        "description": "Pallet Wrapping Film",
        "standard_unit_price": 12.0,
        "currency": "USD",
        "uom": "roll",
        "category": "Packaging"
    },
    "SKU-002": {
        "sku_code": "SKU-002",
        "description": "Industrial Gloves",
        "standard_unit_price": 3.0,
        "currency": "USD",
        "uom": "pair",
        "category": "Safety"
    },
    "SKU-003": {
        "sku_code": "SKU-003",
        "description": "Safety Helmets",
        "standard_unit_price": 15.0,
        "currency": "USD",
        "uom": "piece",
        "category": "Safety"
    },
    "SKU-101": {
        "sku_code": "SKU-101",
        "description": "Container Seals",
        "standard_unit_price": 1.25,
        "currency": "USD",
        "uom": "piece",
        "category": "Logistics"
    },
    "SKU-201": {
        "sku_code": "SKU-201",
        "description": "Cajas de carton",
        "standard_unit_price": 2.50,
        "currency": "EUR",
        "uom": "box",
        "category": "Packaging"
    },
    "SKU-202": {
        "sku_code": "SKU-202",
        "description": "Etiquetas adhesivas",
        "standard_unit_price": 0.30,
        "currency": "EUR",
        "uom": "label",
        "category": "Packaging"
    },
    "SKU-301": {
        "sku_code": "SKU-301",
        "description": "Transportkisten",
        "standard_unit_price": 25.0,
        "currency": "EUR",
        "uom": "crate",
        "category": "Transport"
    },
    "SKU-302": {
        "sku_code": "SKU-302",
        "description": "Sicherheitswesten",
        "standard_unit_price": 10.0,
        "currency": "EUR",
        "uom": "vest",
        "category": "Safety"
    },
    "SKU-401": {
        "sku_code": "SKU-401",
        "description": "Fuel Surcharge",
        "standard_unit_price": 120.0,
        "currency": "USD",
        "uom": "service",
        "category": "Charges"
    },
    "SKU-402": {
        "sku_code": "SKU-402",
        "description": "Express Delivery Boxes",
        "standard_unit_price": 4.5,
        "currency": "USD",
        "uom": "box",
        "category": "Packaging"
    },
    "SKU-501": {
        "sku_code": "SKU-501",
        "description": "Container Transport",
        "standard_unit_price": 8000.0,
        "currency": "INR",
        "uom": "service",
        "category": "Transport"
    },
    "SKU-1001": {
        "sku_code": "SKU-1001",
        "description": "Heavy Duty Pallet Rack",
        "standard_unit_price": 250.0,
        "currency": "USD",
        "uom": "EA",
        "category": "WAREHOUSE"
    },
    "SKU-1002": {
        "sku_code": "SKU-1002",
        "description": "Industrial Forklift Battery",
        "standard_unit_price": 1200.0,
        "currency": "USD",
        "uom": "EA",
        "category": "EQUIPMENT"
    },
    "SKU-1003": {
        "sku_code": "SKU-1003",
        "description": "Hydraulic Jack 5-Ton",
        "standard_unit_price": 180.0,
        "currency": "USD",
        "uom": "EA",
        "category": "TOOLS"
    },
    "SKU-2001": {
        "sku_code": "SKU-2001",
        "description": "Euro-Pallet Standard Wood",
        "standard_unit_price": 25.0,
        "currency": "EUR",
        "uom": "EA",
        "category": "PACKAGING"
    }
}

FALLBACK_POS = {
    "PO-1001": {
        "po_number": "PO-1001",
        "vendor_id": "VEND-001",
        "order_date": date(2025, 1, 15),
        "total_amount": 1410.0,
        "currency": "USD",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-001", "description": "Pallet Wrapping Film", "quantity": 50.0, "unit_price": 12.0, "line_total": 600.0},
            {"line_number": 2, "sku_code": "SKU-002", "description": "Industrial Gloves", "quantity": 120.0, "unit_price": 3.0, "line_total": 360.0},
            {"line_number": 3, "sku_code": "SKU-003", "description": "Safety Helmets", "quantity": 30.0, "unit_price": 15.0, "line_total": 450.0}
        ]
    },
    "PO-1002": {
        "po_number": "PO-1002",
        "vendor_id": "VEND-002",
        "order_date": date(2025, 1, 15),
        "total_amount": 250.0,
        "currency": "USD",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-101", "description": "Container Seals", "quantity": 200.0, "unit_price": 1.25, "line_total": 250.0}
        ]
    },
    "PO-1003": {
        "po_number": "PO-1003",
        "vendor_id": "VEND-003",
        "order_date": date(2025, 1, 15),
        "total_amount": 340.0,
        "currency": "EUR",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-201", "description": "Cajas de carton", "quantity": 100.0, "unit_price": 2.50, "line_total": 250.0},
            {"line_number": 2, "sku_code": "SKU-202", "description": "Etiquetas adhesivas", "quantity": 300.0, "unit_price": 0.30, "line_total": 90.0}
        ]
    },
    "PO-1004": {
        "po_number": "PO-1004",
        "vendor_id": "VEND-004",
        "order_date": date(2025, 1, 15),
        "total_amount": 1600.0,
        "currency": "EUR",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-301", "description": "Transportkisten", "quantity": 40.0, "unit_price": 25.0, "line_total": 1000.0},
            {"line_number": 2, "sku_code": "SKU-302", "description": "Sicherheitswesten", "quantity": 60.0, "unit_price": 10.0, "line_total": 600.0}
        ]
    },
    "PO-1005": {
        "po_number": "PO-1005",
        "vendor_id": "VEND-005",
        "order_date": date(2025, 1, 15),
        "total_amount": 232.5,
        "currency": "USD",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-401", "description": "Fuel Surcharge", "quantity": 1.0, "unit_price": 120.0, "line_total": 120.0},
            {"line_number": 2, "sku_code": "SKU-402", "description": "Express Delivery Boxes", "quantity": 25.0, "unit_price": 4.5, "line_total": 112.5}
        ]
    },
    "PO-1006": {
        "po_number": "PO-1006",
        "vendor_id": "VEND-006",
        "order_date": date(2025, 1, 15),
        "total_amount": 40000.0,
        "currency": "INR",
        "status": "OPEN",
        "line_items": [
            {"line_number": 1, "sku_code": "SKU-501", "description": "Container Transport", "quantity": 5.0, "unit_price": 8000.0, "line_total": 40000.0}
        ]
    },
    "PO-2024-001": {
        "po_number": "PO-2024-001",
        "vendor_id": "VEND-001",
        "order_date": date(2024, 1, 15),
        "total_amount": 3800.0,
        "currency": "USD",
        "status": "OPEN",
        "line_items": [
            {
                "line_number": 1,
                "sku_code": "SKU-1001",
                "description": "Heavy Duty Pallet Rack",
                "quantity": 4.0,
                "unit_price": 250.0,
                "line_total": 1000.0
            },
            {
                "line_number": 2,
                "sku_code": "SKU-1002",
                "description": "Industrial Forklift Battery",
                "quantity": 2.0,
                "unit_price": 1200.0,
                "line_total": 2400.0
            },
            {
                "line_number": 3,
                "sku_code": "SKU-1003",
                "description": "Hydraulic Jack 5-Ton",
                "quantity": 2.0,
                "unit_price": 200.0,
                "line_total": 400.0
            }
        ]
    },
    "PO-2024-002": {
        "po_number": "PO-2024-002",
        "vendor_id": "VEND-002",
        "order_date": date(2024, 2, 1),
        "total_amount": 1250.0,
        "currency": "EUR",
        "status": "OPEN",
        "line_items": [
            {
                "line_number": 1,
                "sku_code": "SKU-2001",
                "description": "Euro-Pallet Standard Wood",
                "quantity": 20.0,
                "unit_price": 25.0,
                "line_total": 500.0
            }
        ]
    }
}


def get_vendor_by_id(vendor_id: str) -> Optional[Dict[str, Any]]:
    """Fetch vendor record by ID."""
    # Try PostgreSQL first if available
    try:
        import psycopg
        dsn = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_DSN")
        if dsn:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT vendor_id, vendor_name, country_code, currency, payment_terms, status FROM erp.vendors WHERE vendor_id = %s",
                        (vendor_id,)
                    )
                    row = cur.fetchone()
                    if row:
                        return {
                            "vendor_id": row[0],
                            "vendor_name": row[1],
                            "country_code": row[2],
                            "currency": row[3],
                            "payment_terms": row[4],
                            "status": row[5]
                        }
    except Exception as e:
        logger.debug(f"DB fetch failed, falling back to local seed: {e}")

    return FALLBACK_VENDORS.get(vendor_id)


def get_sku_by_code(sku_code: str) -> Optional[Dict[str, Any]]:
    """Fetch SKU record by SKU code."""
    try:
        import psycopg
        dsn = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_DSN")
        if dsn:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT sku_code, description, standard_unit_price, currency, uom, category FROM erp.sku_master WHERE sku_code = %s",
                        (sku_code,)
                    )
                    row = cur.fetchone()
                    if row:
                        return {
                            "sku_code": row[0],
                            "description": row[1],
                            "standard_unit_price": float(row[2]),
                            "currency": row[3],
                            "uom": row[4],
                            "category": row[5]
                        }
    except Exception as e:
        logger.debug(f"DB fetch failed, falling back to local seed: {e}")

    return FALLBACK_SKUS.get(sku_code)


def get_purchase_order_by_number(po_number: str) -> Optional[Dict[str, Any]]:
    """Fetch Purchase Order and its line items."""
    try:
        import psycopg
        dsn = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_DSN")
        if dsn:
            with psycopg.connect(dsn, connect_timeout=2) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT po_number, vendor_id, order_date, total_amount, currency, status FROM erp.purchase_orders WHERE po_number = %s",
                        (po_number,)
                    )
                    po_row = cur.fetchone()
                    if po_row:
                        cur.execute(
                            "SELECT line_number, sku_code, description, quantity, unit_price, line_total FROM erp.po_line_items WHERE po_number = %s ORDER BY line_number",
                            (po_number,)
                        )
                        lines = [
                            {
                                "line_number": r[0],
                                "sku_code": r[1],
                                "description": r[2],
                                "quantity": float(r[3]),
                                "unit_price": float(r[4]),
                                "line_total": float(r[5])
                            }
                            for r in cur.fetchall()
                        ]
                        return {
                            "po_number": po_row[0],
                            "vendor_id": po_row[1],
                            "order_date": po_row[2],
                            "total_amount": float(po_row[3]),
                            "currency": po_row[4],
                            "status": po_row[5],
                            "line_items": lines
                        }
    except Exception as e:
        logger.debug(f"DB fetch failed, falling back to local seed: {e}")

    return FALLBACK_POS.get(po_number)
