"""Business Validation Specialist Agent (Google ADK + A2A)."""

import json
from typing import Any, Dict

from agents.base_a2a import BaseA2AServer
from shared.config.settings import get_settings
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("business_validation_agent")
settings = get_settings()

server = BaseA2AServer(
    name="business-validation-agent",
    port=9002,
    description="Cross-references invoice data against enterprise ERP records via Mock ERP service.",
    capabilities={"erp_validation": True, "discrepancy_detection": True},
    input_schema={"type": "object", "properties": {"invoice_data": {"type": "object"}}, "required": ["invoice_data"]},
    output_schema={"type": "object", "properties": {"is_valid": {"type": "boolean"}, "discrepancies": {"type": "array"}}}
)


def handle_business_validation_task(invoice_data: Dict[str, Any], **kwargs) -> Dict[str, Any]:
    """Execute business validation task using ERP MCP tools."""
    po_number = invoice_data.get("po_number")
    if not po_number:
        return {
            "is_valid": False,
            "discrepancies": [{
                "field_name": "po_number",
                "invoice_value": None,
                "erp_value": "Required",
                "deviation_pct": 0.0,
                "severity": "CRITICAL",
                "description": "Invoice does not specify a Purchase Order number."
            }],
            "summary": "Missing required Purchase Order number."
        }

    # Fetch PO from Validation MCP tool or directly
    po_data = None
    mcp_url = f"{settings.validation_mcp_url}/tools/call"
    try:
        with HttpClient(timeout=15) as client:
            resp = client.post(
                mcp_url,
                json={"name": "get_purchase_order", "arguments": {"po_number": po_number}}
            )
            if resp.status_code == 200:
                res_content = json.loads(resp.json()["content"][0]["text"])
                if res_content.get("found"):
                    po_data = res_content.get("po_data")
    except Exception as e:
        logger.debug(f"Calling validation MCP failed ({e}). Attempting direct mock fallback.")

    if not po_data:
        from mcp_servers.validation_erp_mcp.server import calculate_discrepancies, get_purchase_order
        po_res = get_purchase_order(po_number)
        if po_res.get("found"):
            po_data = po_res.get("po_data")

    if not po_data:
        return {
            "is_valid": False,
            "discrepancies": [{
                "field_name": "po_number",
                "invoice_value": po_number,
                "erp_value": "NOT_FOUND",
                "deviation_pct": 0.0,
                "severity": "CRITICAL",
                "description": f"Purchase Order '{po_number}' does not exist in ERP master records."
            }],
            "summary": f"PO {po_number} not found in enterprise records."
        }

    # Calculate discrepancies
    from mcp_servers.validation_erp_mcp.server import calculate_discrepancies
    result = calculate_discrepancies(invoice_data, po_data)
    return result


server.set_task_handler(handle_business_validation_task)
app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9002)
