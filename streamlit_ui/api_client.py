"""Backend HTTP API Client for Streamlit Frontend."""

import os
import time
from typing import Any, Callable, Dict, List, Optional

import requests

TERMINAL_OR_REVIEW_STATUSES = {
    "COMPLETED",
    "AWAITING_REVIEW",
    "REJECTED",
    "FAILED",
    "SKIPPED_DUPLICATE",
}


class OrchestratorAPIClient:
    """Client for communicating with the FastAPI Agent Orchestrator."""

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = (base_url or os.getenv("AGENT_BASE_URL", "http://localhost:8000")).rstrip("/")
        self.api_key = api_key or os.getenv("API_AUTH_KEY", "")
        self.headers = {"X-API-Key": self.api_key} if self.api_key else {}

    def get_health(self) -> Dict[str, Any]:
        try:
            resp = requests.get(f"{self.base_url}/health", headers=self.headers, timeout=5)
            return resp.json() if resp.status_code == 200 else {"status": "unhealthy"}
        except requests.exceptions.RequestException as exc:
            return {"status": "unhealthy", "error": str(exc)}

    def list_invoices(self) -> List[Dict[str, Any]]:
        try:
            resp = requests.get(f"{self.base_url}/invoices", headers=self.headers, timeout=10)
            return resp.json() if resp.status_code == 200 else []
        except requests.exceptions.RequestException:
            return []

    def get_invoice(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        try:
            resp = requests.get(f"{self.base_url}/invoices/{invoice_id}", headers=self.headers, timeout=10)
            return resp.json() if resp.status_code == 200 else None
        except requests.exceptions.RequestException:
            return None

    def get_invoice_status(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        """Fetch lightweight processing status for an invoice job."""
        try:
            resp = requests.get(f"{self.base_url}/invoices/{invoice_id}/status", headers=self.headers, timeout=10)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 404:
                return None
            return {"invoice_id": invoice_id, "processing_status": "POLL_ERROR", "error": resp.text}
        except requests.exceptions.Timeout:
            return {"invoice_id": invoice_id, "processing_status": "POLL_ERROR", "error": "Status request timed out."}
        except requests.exceptions.RequestException as exc:
            return {"invoice_id": invoice_id, "processing_status": "POLL_ERROR", "error": str(exc)}

    def upload_invoice(self, file_bytes: bytes, filename: str, timeout: int = 30) -> Dict[str, Any]:
        """Submit invoice upload asynchronously (expects 202 Accepted or 200 OK for duplicates)."""
        files = {"file": (filename, file_bytes)}
        try:
            resp = requests.post(
                f"{self.base_url}/invoices/upload",
                files=files,
                headers=self.headers,
                timeout=timeout,
            )
            if resp.status_code in (200, 202):
                return resp.json()
            try:
                detail = resp.json().get("detail") or resp.text
            except Exception:
                detail = resp.text
            return {"error": detail, "status_code": resp.status_code}
        except requests.exceptions.Timeout:
            return {
                "error": "Upload submission timed out before the orchestrator acknowledged receipt.",
                "timed_out": True,
            }
        except requests.exceptions.RequestException as exc:
            return {"error": f"Upload request failed: {exc}", "timed_out": False}

    def poll_invoice_until_complete(
        self,
        invoice_id: str,
        *,
        timeout_seconds: float = 180.0,
        poll_interval: float = 2.0,
        on_status: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Poll GET /invoices/{invoice_id}/status until completion, human review, or failure."""
        deadline = time.monotonic() + max(0.1, timeout_seconds)
        last_status: Dict[str, Any] = {"invoice_id": invoice_id, "processing_status": "QUEUED"}

        while True:
            status_payload = self.get_invoice_status(invoice_id)
            if status_payload is not None:
                proc_status = status_payload.get("processing_status") or status_payload.get("status")
                if proc_status and proc_status != "POLL_ERROR":
                    last_status = status_payload
                    if on_status is not None:
                        on_status(status_payload)
                    if proc_status in TERMINAL_OR_REVIEW_STATUSES:
                        details = self.get_invoice(invoice_id)
                        if details:
                            return details
                        return status_payload

            if time.monotonic() >= deadline:
                return {
                    **last_status,
                    "invoice_id": invoice_id,
                    "processing_status": "TIMEOUT",
                    "timed_out": True,
                    "error_message": (
                        f"Processing is still running after {int(timeout_seconds)}s. "
                        "Use the Invoice Inspector below to check updated status."
                    ),
                }

            time.sleep(min(poll_interval, max(0.05, deadline - time.monotonic())))

    def get_pending_reviews(self) -> List[Dict[str, Any]]:
        try:
            resp = requests.get(f"{self.base_url}/feedback/pending", headers=self.headers, timeout=10)
            return resp.json() if resp.status_code == 200 else []
        except requests.exceptions.RequestException:
            return []

    def submit_feedback(self, invoice_id: str, action: str, corrections: Dict[str, Any], comments: str = "", corrected_by: str = "auditor") -> Dict[str, Any]:
        payload = {
            "invoice_id": invoice_id,
            "action": action,
            "corrections": corrections,
            "comments": comments,
            "corrected_by": corrected_by
        }
        try:
            resp = requests.post(f"{self.base_url}/feedback/submit", json=payload, headers=self.headers, timeout=30)
            return resp.json() if resp.status_code == 200 else {"error": resp.text}
        except requests.exceptions.Timeout:
            return {"error": "Feedback submission timed out.", "timed_out": True}
        except requests.exceptions.RequestException as exc:
            return {"error": str(exc)}

    def ask_question(self, question: str, invoice_id: Optional[str] = None) -> Dict[str, Any]:
        payload = {"question": question, "invoice_id": invoice_id}
        try:
            resp = requests.post(f"{self.base_url}/query", json=payload, headers=self.headers, timeout=90)
            return resp.json() if resp.status_code == 200 else {"answer": f"Error: {resp.text}"}
        except requests.exceptions.Timeout:
            return {"answer": "Query timed out waiting for the RAG pipeline. Please try again."}
        except requests.exceptions.RequestException as exc:
            return {"answer": f"Query failed: {exc}"}

    def get_html_report(self, invoice_id: str) -> str:
        try:
            resp = requests.get(f"{self.base_url}/reports/{invoice_id}/html", headers=self.headers, timeout=10)
            return resp.text if resp.status_code == 200 else "<p>Report unavailable.</p>"
        except requests.exceptions.RequestException:
            return "<p>Report unavailable.</p>"

    def get_json_report(self, invoice_id: str) -> Dict[str, Any]:
        try:
            resp = requests.get(f"{self.base_url}/reports/{invoice_id}/json", headers=self.headers, timeout=10)
            return resp.json() if resp.status_code == 200 else {}
        except requests.exceptions.RequestException:
            return {}
