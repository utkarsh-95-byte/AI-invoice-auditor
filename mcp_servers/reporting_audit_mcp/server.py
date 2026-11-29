"""Reporting and Audit MCP Server."""

import json
from datetime import datetime
from typing import Any, Dict, List

from mcp_servers.base_mcp import BaseMCPServer
from shared.utils.logger import get_logger

logger = get_logger("reporting_audit_mcp")

server = BaseMCPServer(name="reporting-audit-mcp", port=8105)


def format_recommendation(discrepancies: List[Dict[str, Any]], missing_fields: List[str], translation_confidence: float = 1.0) -> Dict[str, Any]:
    """Determine initial recommendation: APPROVE or MANUAL_REVIEW (never auto-reject)."""
    critical_count = sum(1 for d in discrepancies if d.get("severity") == "CRITICAL")
    warning_count = sum(1 for d in discrepancies if d.get("severity") == "WARNING")
    total_discrepancies = len(discrepancies)

    if total_discrepancies > 0 or len(missing_fields) > 0 or translation_confidence < 0.70:
        recommendation = "MANUAL_REVIEW"
        reason_parts = []
        if critical_count > 0:
            reason_parts.append(f"{critical_count} critical discrepancy(ies)")
        if warning_count > 0:
            reason_parts.append(f"{warning_count} warning(s)")
        if len(missing_fields) > 0:
            reason_parts.append(f"{len(missing_fields)} missing field(s): {', '.join(missing_fields)}")
        if translation_confidence < 0.70:
            reason_parts.append(f"translation confidence {translation_confidence:.2f}")
        reason = f"Discrepancies detected. Forwarded for human review: {', '.join(reason_parts)}."
    else:
        recommendation = "APPROVE"
        reason = "All invoice fields, calculations, and ERP purchase order line items match perfectly."

    return {
        "recommendation": recommendation,
        "reason": reason,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "missing_fields_count": len(missing_fields)
    }


def generate_json_report(report_data: Dict[str, Any]) -> Dict[str, Any]:
    """Generate structured JSON audit report."""
    if report_data.get("recommendation"):
        rec = {
            "recommendation": report_data["recommendation"],
            "reason": report_data.get("recommendation_reason") or "Auditor decision applied."
        }
    else:
        rec = format_recommendation(
            discrepancies=report_data.get("discrepancies", []),
            missing_fields=report_data.get("missing_fields", []),
            translation_confidence=float(report_data.get("translation_confidence") or 1.0)
        )

    full_report = {
        "invoice_id": report_data.get("invoice_id"),
        "invoice_number": report_data.get("invoice_number"),
        "vendor_name": report_data.get("vendor_name"),
        "po_number": report_data.get("po_number"),
        "total_amount": report_data.get("total_amount"),
        "currency": report_data.get("currency", "USD"),
        "source_language": report_data.get("source_language", "en"),
        "translation_confidence": report_data.get("translation_confidence", 1.0),
        "recommendation": rec["recommendation"],
        "recommendation_reason": rec["reason"],
        "discrepancies": report_data.get("discrepancies", []),
        "missing_fields": report_data.get("missing_fields", []),
        "generated_at": datetime.utcnow().isoformat()
    }
    return {"json_report": json.dumps(full_report, indent=2), "summary": rec["reason"]}


def generate_html_report(report_data: Dict[str, Any]) -> Dict[str, Any]:
    """Generate professional HTML audit report."""
    if report_data.get("recommendation"):
        rec = {
            "recommendation": report_data["recommendation"],
            "reason": report_data.get("recommendation_reason") or "Auditor decision applied."
        }
    else:
        rec = format_recommendation(
            discrepancies=report_data.get("discrepancies", []),
            missing_fields=report_data.get("missing_fields", []),
            translation_confidence=float(report_data.get("translation_confidence") or 1.0)
        )

    rec_color = "#28a745" if rec["recommendation"] == "APPROVE" else ("#ffc107" if rec["recommendation"] == "MANUAL_REVIEW" else "#dc3545")

    discrepancy_rows = "".join([
        f"<tr><td>{d.get('field_name')}</td><td>{d.get('invoice_value')}</td><td>{d.get('erp_value')}</td><td>{d.get('deviation_pct')}%</td><td><strong>{d.get('severity')}</strong></td></tr>"
        for d in report_data.get("discrepancies", [])
    ]) or "<tr><td colspan='5'>No discrepancies detected.</td></tr>"

    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>AI Invoice Audit Report - {report_data.get('invoice_number', 'N/A')}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; margin: 30px; color: #333; }}
        h1 {{ color: #1a365d; }}
        .badge {{ display: inline-block; padding: 6px 12px; border-radius: 4px; color: #fff; font-weight: bold; background: {rec_color}; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background-color: #f7fafc; }}
        .header-box {{ background: #edf2f7; padding: 15px; border-radius: 6px; margin-bottom: 20px; }}
    </style>
</head>
<body>
    <h1>AI Invoice Audit Report</h1>
    <div class="header-box">
        <p><strong>Invoice ID:</strong> {report_data.get('invoice_id')}</p>
        <p><strong>Invoice Number:</strong> {report_data.get('invoice_number', 'N/A')}</p>
        <p><strong>Vendor:</strong> {report_data.get('vendor_name', 'N/A')}</p>
        <p><strong>PO Number:</strong> {report_data.get('po_number', 'N/A')}</p>
        <p><strong>Total Amount:</strong> {report_data.get('total_amount')} {report_data.get('currency', 'USD')}</p>
        <p><strong>Recommendation:</strong> <span class="badge">{rec['recommendation']}</span></p>
        <p><strong>Reason:</strong> {rec['reason']}</p>
    </div>

    <h3>Discrepancies vs Enterprise ERP</h3>
    <table>
        <thead>
            <tr><th>Field</th><th>Invoice Value</th><th>ERP PO Value</th><th>Deviation</th><th>Severity</th></tr>
        </thead>
        <tbody>
            {discrepancy_rows}
        </tbody>
    </table>
    <p><small>Generated at {datetime.utcnow().isoformat()} by AI Invoice Auditor</small></p>
</body>
</html>
"""
    return {"html_report": html}


def validate_report_schema(report_data: Dict[str, Any]) -> Dict[str, Any]:
    """Check required fields on report data."""
    required = ["invoice_id", "recommendation"]
    valid = all(k in report_data for k in required)
    return {"is_valid": valid}


# Register tools
server.register_tool(
    name="format_recommendation",
    description="Evaluate audit findings and formulate approval/review/reject recommendation",
    input_schema={
        "type": "object",
        "properties": {
            "discrepancies": {"type": "array", "items": {"type": "object"}},
            "missing_fields": {"type": "array", "items": {"type": "string"}},
            "translation_confidence": {"type": "number", "default": 1.0}
        },
        "required": ["discrepancies", "missing_fields"]
    },
    handler=format_recommendation
)
server.register_tool(
    name="generate_json_report",
    description="Build JSON formatted audit report",
    input_schema={"type": "object", "properties": {"report_data": {"type": "object"}}, "required": ["report_data"]},
    handler=generate_json_report
)
server.register_tool(
    name="generate_html_report",
    description="Build HTML formatted audit report",
    input_schema={"type": "object", "properties": {"report_data": {"type": "object"}}, "required": ["report_data"]},
    handler=generate_html_report
)
server.register_tool(
    name="validate_report_schema",
    description="Validate schema compliance of generated report",
    input_schema={"type": "object", "properties": {"report_data": {"type": "object"}}, "required": ["report_data"]},
    handler=validate_report_schema
)

app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8105)
