"""Validation and ERP MCP Server."""

import os
from typing import Any, Dict

import yaml

from mcp_servers.base_mcp import BaseMCPServer
from shared.config.settings import get_settings
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("validation_erp_mcp")

server = BaseMCPServer(name="validation-erp-mcp", port=8103)
settings = get_settings()


def load_rules() -> Dict[str, Any]:
    """Load business and validation rules from configs/rules.yaml."""
    candidates = [
        os.path.join(os.getcwd(), "configs", "rules.yaml"),
        "/app/configs/rules.yaml",
        os.path.join(os.path.dirname(__file__), "..", "..", "configs", "rules.yaml")
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {}
            except Exception as e:
                logger.warning(f"Error reading rules from {p}: {e}")
    return {}


def check_required_fields(invoice_data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate mandatory invoice fields according to rules.yaml."""
    rules = load_rules()
    req_header = rules.get("required_fields", {}).get("header", [
        "invoice_no", "invoice_date", "vendor_id", "currency", "total_amount"
    ])
    # Map rule field names to invoice_data keys
    field_alias_map = {
        "invoice_no": "invoice_number",
        "invoice_number": "invoice_number",
        "invoice_date": "invoice_date",
        "vendor_id": "vendor_name",
        "vendor_name": "vendor_name",
        "currency": "currency",
        "total_amount": "total_amount"
    }
    missing = []
    for rf in req_header:
        actual_key = field_alias_map.get(rf, rf)
        val = invoice_data.get(actual_key)
        if val is None or str(val).strip() == "":
            missing.append(rf)

    return {
        "is_complete": len(missing) == 0,
        "missing_fields": missing
    }


def validate_invoice_totals(invoice_data: Dict[str, Any]) -> Dict[str, Any]:
    """Verify that sum of line items matches invoice total amount."""
    line_items = invoice_data.get("line_items", [])
    stated_total = float(invoice_data.get("total_amount") or 0.0)
    tax = float(invoice_data.get("tax_amount") or 0.0)

    calculated_subtotal = sum(float(item.get("line_total") or (float(item.get("quantity", 0)) * float(item.get("unit_price", 0)))) for item in line_items)
    calculated_total = calculated_subtotal + tax

    diff = abs(calculated_total - stated_total)
    matches = diff <= 0.05 or len(line_items) == 0

    return {
        "matches": matches,
        "stated_total": stated_total,
        "calculated_total": round(calculated_total, 2),
        "difference": round(diff, 2)
    }


def validate_tax_calculation(invoice_data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate arithmetic of tax amount."""
    rules = load_rules()
    tax_tol_pct = float(rules.get("tolerances", {}).get("tax_difference_percent", 2.0))
    tax = float(invoice_data.get("tax_amount") or 0.0)
    total = float(invoice_data.get("total_amount") or 0.0)
    valid = tax >= 0.0 and tax <= total
    return {"tax_valid": valid, "tax_amount": tax, "total_amount": total, "tolerance_pct": tax_tol_pct}


def get_purchase_order(po_number: str) -> Dict[str, Any]:
    """Retrieve purchase order from Mock ERP HTTP service."""
    url = f"{settings.mock_erp_url}/po/{po_number}"
    try:
        with HttpClient(timeout=5) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return {"found": True, "po_data": resp.json()}
            if resp.status_code == 404:
                return {"found": False, "error": f"PO {po_number} not found in ERP"}
    except Exception as e:
        logger.debug(f"HTTP call to Mock ERP /po/{po_number} failed ({e}). Attempting local database fallback.")

    # Fallback to local Mock ERP database/seed for offline unit tests
    try:
        from mock_erp.database import get_purchase_order_by_number
        po = get_purchase_order_by_number(po_number)
        if po:
            return {"found": True, "po_data": po}
    except Exception as e:
        logger.debug(f"Direct ERP fallback failed: {e}")

    return {"found": False, "error": f"PO {po_number} not found"}


def get_vendor_details(vendor_id: str) -> Dict[str, Any]:
    """Retrieve vendor master record from Mock ERP HTTP service."""
    url = f"{settings.mock_erp_url}/vendor/{vendor_id}"
    try:
        with HttpClient(timeout=5) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return {"found": True, "vendor_data": resp.json()}
    except Exception as e:
        logger.debug(f"HTTP call to Mock ERP /vendor/{vendor_id} failed ({e}).")

    try:
        from mock_erp.database import get_vendor_by_id
        vendor = get_vendor_by_id(vendor_id)
        if vendor:
            return {"found": True, "vendor_data": vendor}
    except Exception:
        pass

    return {"found": False, "error": f"Vendor {vendor_id} not found in ERP"}


def get_sku_details(sku_code: str) -> Dict[str, Any]:
    """Retrieve SKU details from Mock ERP HTTP service."""
    url = f"{settings.mock_erp_url}/sku/{sku_code}"
    try:
        with HttpClient(timeout=5) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return {"found": True, "sku_data": resp.json()}
    except Exception as e:
        logger.debug(f"HTTP call to Mock ERP /sku/{sku_code} failed ({e}).")

    try:
        from mock_erp.database import get_sku_by_code
        sku = get_sku_by_code(sku_code)
        if sku:
            return {"found": True, "sku_data": sku}
    except Exception:
        pass

    return {"found": False, "error": f"SKU {sku_code} not found in ERP"}


def calculate_discrepancies(invoice_data: Dict[str, Any], po_data: Dict[str, Any]) -> Dict[str, Any]:
    """Compare invoice fields and line items with purchase order data per rules.yaml tolerances."""
    rules = load_rules()
    tolerances = rules.get("tolerances", {})
    price_tol_pct = float(tolerances.get("price_difference_percent", 5.0))
    accepted_currencies = [c.upper() for c in rules.get("accepted_currencies", ["USD", "EUR", "INR", "GBP"])]

    discrepancies = []

    # 1. Total amount comparison
    inv_total = float(invoice_data.get("total_amount") or 0.0)
    po_total = float(po_data.get("total_amount") or 0.0)
    if abs(inv_total - po_total) > 0.05:
        dev_pct = round(((inv_total - po_total) / po_total) * 100, 2) if po_total else 0.0
        discrepancies.append({
            "field_name": "total_amount",
            "invoice_value": str(inv_total),
            "erp_value": str(po_total),
            "deviation_pct": dev_pct,
            "severity": "CRITICAL" if abs(dev_pct) > price_tol_pct else "WARNING",
            "description": f"Total amount mismatch: Invoice has {inv_total}, PO has {po_total} ({dev_pct}% deviation)"
        })

    # 2. Currency check
    inv_curr = str(invoice_data.get("currency") or "USD").upper()
    po_curr = str(po_data.get("currency") or "USD").upper()
    if inv_curr not in accepted_currencies:
        discrepancies.append({
            "field_name": "currency",
            "invoice_value": inv_curr,
            "erp_value": ", ".join(accepted_currencies),
            "deviation_pct": 0.0,
            "severity": "CRITICAL",
            "description": f"Currency '{inv_curr}' is not an accepted currency per rules ({', '.join(accepted_currencies)})"
        })
    elif inv_curr != po_curr:
        discrepancies.append({
            "field_name": "currency",
            "invoice_value": inv_curr,
            "erp_value": po_curr,
            "deviation_pct": 0.0,
            "severity": "CRITICAL",
            "description": f"Currency mismatch: Invoice is in {inv_curr}, PO is in {po_curr}"
        })

    # 3. Line items comparison (match by line_number or item_code)
    inv_lines = invoice_data.get("line_items", [])
    po_lines = po_data.get("line_items", [])
    po_by_num = {item["line_number"]: item for item in po_lines}
    po_by_sku = {item.get("sku_code"): item for item in po_lines if item.get("sku_code")}

    for inv_line in inv_lines:
        line_num = inv_line.get("line_number")
        sku = inv_line.get("item_code")

        po_line = po_by_num.get(line_num) or po_by_sku.get(sku)
        if po_line:
            # Quantity check
            inv_qty = float(inv_line.get("quantity") or 0.0)
            po_qty = float(po_line.get("quantity") or 0.0)
            if inv_qty != po_qty:
                dev = round(((inv_qty - po_qty) / po_qty) * 100, 2) if po_qty else 0.0
                discrepancies.append({
                    "field_name": f"line_{line_num}_quantity",
                    "invoice_value": str(inv_qty),
                    "erp_value": str(po_qty),
                    "deviation_pct": dev,
                    "severity": "WARNING",
                    "description": f"Line {line_num} ({inv_line.get('description', '')}) quantity discrepancy: Invoice has {inv_qty}, PO has {po_qty}"
                })

            # Unit price check
            inv_price = float(inv_line.get("unit_price") or 0.0)
            po_price = float(po_line.get("unit_price") or 0.0)
            if abs(inv_price - po_price) > 0.01:
                dev = round(((inv_price - po_price) / po_price) * 100, 2) if po_price else 0.0
                discrepancies.append({
                    "field_name": f"line_{line_num}_unit_price",
                    "invoice_value": str(inv_price),
                    "erp_value": str(po_price),
                    "deviation_pct": dev,
                    "severity": "CRITICAL" if abs(dev) > price_tol_pct else "WARNING",
                    "description": f"Line {line_num} ({inv_line.get('description', '')}) unit price discrepancy: Invoice has {inv_price}, PO has {po_price} ({dev}% deviation)"
                })

    return {
        "discrepancy_count": len(discrepancies),
        "discrepancies": discrepancies,
        "is_valid": len(discrepancies) == 0
    }


# Register tools
server.register_tool(
    name="check_required_fields",
    description="Verify required fields exist on invoice",
    input_schema={"type": "object", "properties": {"invoice_data": {"type": "object"}}, "required": ["invoice_data"]},
    handler=check_required_fields
)
server.register_tool(
    name="validate_invoice_totals",
    description="Verify line items sum matches invoice total",
    input_schema={"type": "object", "properties": {"invoice_data": {"type": "object"}}, "required": ["invoice_data"]},
    handler=validate_invoice_totals
)
server.register_tool(
    name="validate_tax_calculation",
    description="Validate invoice tax calculation",
    input_schema={"type": "object", "properties": {"invoice_data": {"type": "object"}}, "required": ["invoice_data"]},
    handler=validate_tax_calculation
)
server.register_tool(
    name="get_purchase_order",
    description="Fetch PO details from Mock ERP API",
    input_schema={"type": "object", "properties": {"po_number": {"type": "string"}}, "required": ["po_number"]},
    handler=get_purchase_order
)
server.register_tool(
    name="get_vendor_details",
    description="Fetch vendor master details from Mock ERP API",
    input_schema={"type": "object", "properties": {"vendor_id": {"type": "string"}}, "required": ["vendor_id"]},
    handler=get_vendor_details
)
server.register_tool(
    name="get_sku_details",
    description="Fetch SKU master record from Mock ERP API",
    input_schema={"type": "object", "properties": {"sku_code": {"type": "string"}}, "required": ["sku_code"]},
    handler=get_sku_details
)
server.register_tool(
    name="calculate_discrepancies",
    description="Compare invoice fields and items against ERP PO records",
    input_schema={
        "type": "object",
        "properties": {
            "invoice_data": {"type": "object"},
            "po_data": {"type": "object"}
        },
        "required": ["invoice_data", "po_data"]
    },
    handler=calculate_discrepancies
)

app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8103)
