"""Backend HTTP API Client for Streamlit Frontend."""

import os
from typing import Any, Dict, List, Optional

import requests


class OrchestratorAPIClient:
    """Client for communicating with the FastAPI Agent Orchestrator."""

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = (base_url or os.getenv("AGENT_BASE_URL", "http://localhost:8000")).rstrip("/")
        self.api_key = api_key or os.getenv("API_AUTH_KEY", "")
        self.headers = {"X-API-Key": self.api_key} if self.api_key else {}

    def get_health(self) -> Dict[str, Any]:
        resp = requests.get(f"{self.base_url}/health", headers=self.headers, timeout=5)
        return resp.json() if resp.status_code == 200 else {"status": "unhealthy"}

    def list_invoices(self) -> List[Dict[str, Any]]:
        resp = requests.get(f"{self.base_url}/invoices", headers=self.headers, timeout=10)
        return resp.json() if resp.status_code == 200 else []

    def get_invoice(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        resp = requests.get(f"{self.base_url}/invoices/{invoice_id}", headers=self.headers, timeout=10)
        return resp.json() if resp.status_code == 200 else None

    def upload_invoice(self, file_bytes: bytes, filename: str) -> Dict[str, Any]:
        files = {"file": (filename, file_bytes)}
        resp = requests.post(f"{self.base_url}/invoices/upload", files=files, headers=self.headers, timeout=60)
        return resp.json() if resp.status_code == 200 else {"error": resp.text}

    def get_pending_reviews(self) -> List[Dict[str, Any]]:
        resp = requests.get(f"{self.base_url}/feedback/pending", headers=self.headers, timeout=10)
        return resp.json() if resp.status_code == 200 else []

    def submit_feedback(self, invoice_id: str, action: str, corrections: Dict[str, Any], comments: str = "", corrected_by: str = "auditor") -> Dict[str, Any]:
        payload = {
            "invoice_id": invoice_id,
            "action": action,
            "corrections": corrections,
            "comments": comments,
            "corrected_by": corrected_by
        }
        resp = requests.post(f"{self.base_url}/feedback/submit", json=payload, headers=self.headers, timeout=20)
        return resp.json() if resp.status_code == 200 else {"error": resp.text}

    def ask_question(self, question: str, invoice_id: Optional[str] = None) -> Dict[str, Any]:
        payload = {"question": question, "invoice_id": invoice_id}
        resp = requests.post(f"{self.base_url}/query", json=payload, headers=self.headers, timeout=90)
        return resp.json() if resp.status_code == 200 else {"answer": f"Error: {resp.text}"}

    def get_html_report(self, invoice_id: str) -> str:
        resp = requests.get(f"{self.base_url}/reports/{invoice_id}/html", headers=self.headers, timeout=10)
        return resp.text if resp.status_code == 200 else "<p>Report unavailable.</p>"

    def get_json_report(self, invoice_id: str) -> Dict[str, Any]:
        resp = requests.get(f"{self.base_url}/reports/{invoice_id}/json", headers=self.headers, timeout=10)
        return resp.json() if resp.status_code == 200 else {}
