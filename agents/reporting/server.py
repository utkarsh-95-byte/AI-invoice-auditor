"""Reporting Specialist Agent (Google ADK + A2A)."""

import json
import httpx
from typing import Dict, Any
from agents.base_a2a import BaseA2AServer
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("reporting_agent")
settings = get_settings()

server = BaseA2AServer(
    name="reporting-agent",
    port=9003,
    description="Consolidates extraction, validation, and discrepancies into final audit reports and recommendations.",
    capabilities={"reporting": True, "html_generation": True, "json_generation": True},
    input_schema={"type": "object", "properties": {"report_data": {"type": "object"}}, "required": ["report_data"]},
    output_schema={"type": "object", "properties": {"recommendation": {"type": "string"}, "summary": {"type": "string"}, "json_report": {"type": "string"}, "html_report": {"type": "string"}}}
)


def handle_reporting_task(report_data: Dict[str, Any], **kwargs) -> Dict[str, Any]:
    """Execute reporting task using Reporting MCP tools."""
    from mcp_servers.reporting_audit_mcp.server import (
        format_recommendation, generate_json_report, generate_html_report
    )

    discrepancies = report_data.get("discrepancies", [])
    missing_fields = report_data.get("missing_fields", [])
    confidence = float(report_data.get("translation_confidence") or 1.0)

    rec = format_recommendation(discrepancies, missing_fields, confidence)
    json_rep = generate_json_report(report_data)
    html_rep = generate_html_report(report_data)

    return {
        "recommendation": rec["recommendation"],
        "recommendation_reason": rec["reason"],
        "summary": rec["reason"],
        "json_report": json_rep["json_report"],
        "html_report": html_rep["html_report"],
        "critical_count": rec["critical_count"],
        "warning_count": rec["warning_count"]
    }


server.set_task_handler(handle_reporting_task)
app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9003)
