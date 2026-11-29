"""Audit Reports API endpoints."""

import os
import re

from fastapi import APIRouter, HTTPException, Response

from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from shared.config.settings import get_settings

router = APIRouter(prefix="/reports", tags=["Reports"])
settings = get_settings()
repo = InvoiceRepository()

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _validate_invoice_id(invoice_id: str) -> None:
    if not _SAFE_ID_RE.match(invoice_id):
        raise HTTPException(status_code=400, detail="Invalid invoice_id format.")


@router.get("/{invoice_id}/json")
def get_json_report(invoice_id: str):
    """Retrieve JSON formatted audit report."""
    _validate_invoice_id(invoice_id)
    inv = repo.get_invoice(invoice_id)
    reports_dir = settings.reports_dir
    json_path = os.path.join(reports_dir, f"{invoice_id}_report.json")

    if os.path.exists(json_path) and inv:
        try:
            import json
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data.get("recommendation") == inv.get("recommendation"):
                    return Response(content=json.dumps(data, indent=2), media_type="application/json")
        except Exception:
            pass

    # Check PostgreSQL audit.audit_reports table
    if repo.db.check_connection():
        try:
            with repo.db.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT report_content FROM audit.audit_reports WHERE invoice_id = %s AND report_type = 'JSON' ORDER BY id DESC LIMIT 1;",
                        (invoice_id,)
                    )
                    row = cur.fetchone()
                    if row and row[0]:
                        import json
                        parsed = json.loads(row[0])
                        if not inv or parsed.get("recommendation") == inv.get("recommendation"):
                            return Response(content=row[0], media_type="application/json")
        except Exception:
            pass

    if not inv:
        raise HTTPException(status_code=404, detail="Report not found")

    import json

    from mcp_servers.reporting_audit_mcp.server import generate_json_report
    report_payload = {
        "invoice_id": invoice_id,
        "invoice_number": inv.get("invoice_number"),
        "vendor_name": inv.get("vendor_name"),
        "po_number": inv.get("po_number"),
        "total_amount": inv.get("total_amount"),
        "currency": inv.get("currency", "USD"),
        "source_language": inv.get("source_language", "en"),
        "translation_confidence": inv.get("translation_confidence", 1.0),
        "discrepancies": inv.get("discrepancies", []),
        "missing_fields": [],
        "recommendation": inv.get("recommendation"),
        "recommendation_reason": "Auditor decision applied." if inv.get("recommendation") in ("APPROVE", "REJECT") else "Automated analysis completed."
    }
    rep_res = generate_json_report(report_payload)
    json_content = rep_res.get("json_report", json.dumps(inv))
    try:
        os.makedirs(reports_dir, exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            f.write(json_content)
        repo.save_report(invoice_id, "JSON", json_content, json_path)
    except Exception:
        pass
    return Response(content=json_content, media_type="application/json")


@router.get("/{invoice_id}/html")
def get_html_report(invoice_id: str):
    """Retrieve HTML formatted audit report."""
    _validate_invoice_id(invoice_id)
    inv = repo.get_invoice(invoice_id)
    reports_dir = settings.reports_dir
    html_path = os.path.join(reports_dir, f"{invoice_id}_report.html")

    if os.path.exists(html_path) and inv:
        try:
            with open(html_path, "r", encoding="utf-8") as f:
                content = f.read()
                current_rec = inv.get("recommendation", "MANUAL_REVIEW")
                if f">{current_rec}<" in content:
                    return Response(content=content, media_type="text/html")
        except Exception:
            pass

    # Check PostgreSQL audit.audit_reports table
    if repo.db.check_connection():
        try:
            with repo.db.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT report_content FROM audit.audit_reports WHERE invoice_id = %s AND report_type = 'HTML' ORDER BY id DESC LIMIT 1;",
                        (invoice_id,)
                    )
                    row = cur.fetchone()
                    if row and row[0]:
                        current_rec = (inv.get("recommendation") if inv else "MANUAL_REVIEW") or "MANUAL_REVIEW"
                        if f">{current_rec}<" in row[0]:
                            return Response(content=row[0], media_type="text/html")
        except Exception:
            pass

    if inv:
        from mcp_servers.reporting_audit_mcp.server import generate_html_report
        report_payload = {
            "invoice_id": invoice_id,
            "invoice_number": inv.get("invoice_number"),
            "vendor_name": inv.get("vendor_name"),
            "po_number": inv.get("po_number"),
            "total_amount": inv.get("total_amount"),
            "currency": inv.get("currency", "USD"),
            "source_language": inv.get("source_language", "en"),
            "translation_confidence": inv.get("translation_confidence", 1.0),
            "discrepancies": inv.get("discrepancies", []),
            "missing_fields": [],
            "recommendation": inv.get("recommendation"),
            "recommendation_reason": "Auditor decision applied." if inv.get("recommendation") in ("APPROVE", "REJECT") else "Automated analysis completed."
        }
        rep_res = generate_html_report(report_payload)
        html = rep_res.get("html_report")
        if html:
            try:
                os.makedirs(reports_dir, exist_ok=True)
                with open(html_path, "w", encoding="utf-8") as f:
                    f.write(html)
                repo.save_report(invoice_id, "HTML", html, html_path)
            except Exception:
                pass
            return Response(content=html, media_type="text/html")

    raise HTTPException(status_code=404, detail="HTML report not found")
