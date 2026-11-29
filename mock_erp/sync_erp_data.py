"""Sync Mock ERP master data from ERP_mockdata JSON files to PostgreSQL erp schema."""

import json
import os
from datetime import date

from shared.utils.logger import get_logger

logger = get_logger("sync_erp_data")


def find_mockdata_dir():
    candidates = [
        "/app/ERP_mockdata",
        "/app/mock_erp/ERP_mockdata",
        os.path.join(os.path.dirname(__file__), "ERP_mockdata"),
        os.path.join(os.path.dirname(__file__), "..", "ERP_mockdata")
    ]
    for c in candidates:
        if os.path.exists(c) and os.path.isdir(c):
            return os.path.abspath(c)
    return None


def sync_all_erp_data(dsn: str = None) -> bool:
    mockdata_dir = find_mockdata_dir()
    if not mockdata_dir:
        logger.warning("ERP_mockdata folder not found, skipping sync.")
        return False

    vendors_file = os.path.join(mockdata_dir, "vendors.json")
    skus_file = os.path.join(mockdata_dir, "sku_master.json")
    pos_file = os.path.join(mockdata_dir, "PO Records.json")

    if not (os.path.exists(vendors_file) and os.path.exists(skus_file) and os.path.exists(pos_file)):
        logger.warning(f"Missing one or more ERP JSON files in {mockdata_dir}")
        return False

    with open(vendors_file, "r", encoding="utf-8") as f:
        vendors_data = json.load(f)
    with open(skus_file, "r", encoding="utf-8") as f:
        skus_data = json.load(f)
    with open(pos_file, "r", encoding="utf-8") as f:
        pos_data = json.load(f)

    # Build SKU map from PO records for descriptions and prices
    sku_price_map = {}
    for p in pos_data:
        for itm in p.get("line_items", []):
            code = itm.get("item_code")
            if code and code not in sku_price_map:
                sku_price_map[code] = {
                    "description": itm.get("description", code),
                    "price": float(itm.get("unit_price", 0.0)),
                    "currency": itm.get("currency", "USD")
                }

    db_url = dsn or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_DSN")
    if not db_url:
        logger.warning("No DATABASE_URL found for ERP sync.")
        return False

    try:
        import psycopg
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                # 1. Sync Vendors
                for v in vendors_data:
                    cur.execute("""
                        INSERT INTO erp.vendors (vendor_id, vendor_name, country_code, currency, payment_terms, status)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (vendor_id) DO UPDATE SET
                            vendor_name = EXCLUDED.vendor_name,
                            country_code = EXCLUDED.country_code,
                            currency = EXCLUDED.currency,
                            payment_terms = EXCLUDED.payment_terms,
                            status = EXCLUDED.status;
                    """, (
                        v["vendor_id"],
                        v["vendor_name"],
                        v.get("country", "US"),
                        v.get("currency", "USD"),
                        v.get("payment_terms", "Net 30"),
                        "ACTIVE"
                    ))

                # 2. Sync SKUs
                for s in skus_data:
                    code = s["item_code"]
                    info = sku_price_map.get(code, {})
                    desc = info.get("description", f"Item {code} ({s.get('category', 'General')})")
                    price = info.get("price", 10.0)
                    curr = info.get("currency", "USD")
                    uom = s.get("uom", "EA")
                    cat = s.get("category", "General")

                    cur.execute("""
                        INSERT INTO erp.sku_master (sku_code, description, standard_unit_price, currency, uom, category)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (sku_code) DO UPDATE SET
                            description = EXCLUDED.description,
                            standard_unit_price = EXCLUDED.standard_unit_price,
                            currency = EXCLUDED.currency,
                            uom = EXCLUDED.uom,
                            category = EXCLUDED.category;
                    """, (code, desc, price, curr, uom, cat))

                # Also insert any SKUs referenced in POs not present in sku_master.json
                for code, info in sku_price_map.items():
                    cur.execute("""
                        INSERT INTO erp.sku_master (sku_code, description, standard_unit_price, currency, uom, category)
                        VALUES (%s, %s, %s, %s, 'EA', 'GENERAL')
                        ON CONFLICT (sku_code) DO NOTHING;
                    """, (code, info["description"], info["price"], info["currency"]))

                # 3. Sync Purchase Orders and Line Items
                for p in pos_data:
                    po_num = p["po_number"]
                    vendor_id = p["vendor_id"]
                    lines = p.get("line_items", [])
                    total = sum(float(item.get("qty", 0)) * float(item.get("unit_price", 0)) for item in lines)
                    po_curr = lines[0].get("currency", "USD") if lines else "USD"

                    cur.execute("""
                        INSERT INTO erp.purchase_orders (po_number, vendor_id, order_date, total_amount, currency, status)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (po_number) DO UPDATE SET
                            vendor_id = EXCLUDED.vendor_id,
                            total_amount = EXCLUDED.total_amount,
                            currency = EXCLUDED.currency,
                            status = EXCLUDED.status;
                    """, (po_num, vendor_id, date(2025, 1, 15), total, po_curr, "OPEN"))

                    # Delete old line items and re-insert
                    cur.execute("DELETE FROM erp.po_line_items WHERE po_number = %s", (po_num,))
                    for idx, line in enumerate(lines, 1):
                        qty = float(line.get("qty", 0.0))
                        uprice = float(line.get("unit_price", 0.0))
                        ltotal = round(qty * uprice, 2)
                        cur.execute("""
                            INSERT INTO erp.po_line_items (po_number, line_number, sku_code, description, quantity, unit_price, line_total)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """, (po_num, idx, line.get("item_code"), line.get("description", ""), qty, uprice, ltotal))

            conn.commit()
            logger.info("Successfully synced ERP_mockdata into PostgreSQL erp schema.")
            return True
    except Exception as e:
        logger.error(f"Failed to sync ERP mockdata to PostgreSQL: {e}")
        return False


if __name__ == "__main__":
    sync_all_erp_data()
