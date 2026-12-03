"""HTTP helper providing unified Client with retries, exponential backoff, jitter, and trace propagation."""

import json as json_lib
import random
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

from observability.tracing import (
    get_current_correlation_id,
    get_current_request_id,
    get_current_trace_id,
)
from shared.config.settings import get_settings

RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


class SimpleResponse:
    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text

    def json(self) -> Any:
        return json_lib.loads(self.text)


def _build_trace_headers(headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    merged = dict(headers or {})
    merged.setdefault("X-Trace-ID", get_current_trace_id())
    req_id = get_current_request_id()
    if req_id:
        merged.setdefault("X-Request-ID", req_id)
    corr_id = get_current_correlation_id()
    if corr_id:
        merged.setdefault("X-Correlation-ID", corr_id)
    return merged


class HttpClient:
    """Unified HTTP client with bounded retries, exponential backoff with jitter, and trace headers."""

    def __init__(
        self,
        timeout: float = 10.0,
        max_retries: Optional[int] = None,
        backoff_base: Optional[float] = None,
        retry_on_timeout: bool = True,
    ):
        settings = get_settings()
        self.timeout = timeout
        self.max_retries = settings.http_max_retries if max_retries is None else max(0, max_retries)
        self.backoff_base = settings.http_retry_backoff_base if backoff_base is None else backoff_base
        self.retry_on_timeout = retry_on_timeout

    @staticmethod
    def _is_timeout_exception(exc: Exception) -> bool:
        if isinstance(exc, TimeoutError):
            return True
        if HAS_HTTPX and isinstance(exc, httpx.TimeoutException):
            return True
        if HAS_REQUESTS and isinstance(exc, requests.Timeout):
            return True
        return "timeout" in type(exc).__name__.lower()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def _sleep_with_jitter(self, attempt: int) -> None:
        delay = self.backoff_base * (2 ** attempt)
        jitter = random.uniform(0, delay * 0.25)
        time.sleep(min(delay + jitter, 10.0))

    def _request(
        self,
        method: str,
        url: str,
        payload: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ):
        req_headers = _build_trace_headers(headers)
        last_exc: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                if HAS_HTTPX:
                    with httpx.Client(timeout=self.timeout) as client:
                        resp = client.request(method, url, json=payload, headers=req_headers)
                elif HAS_REQUESTS:
                    resp = requests.request(method, url, json=payload, headers=req_headers, timeout=self.timeout)
                else:
                    resp = self._urllib_request(method, url, payload, req_headers)

                if resp.status_code not in RETRYABLE_STATUS_CODES or attempt == self.max_retries:
                    return resp
            except Exception as exc:
                last_exc = exc
                if (not self.retry_on_timeout and self._is_timeout_exception(exc)) or attempt == self.max_retries:
                    raise

            self._sleep_with_jitter(attempt)

        if last_exc:
            raise last_exc
        raise RuntimeError(f"HTTP {method} failed for {url}")

    def _urllib_request(
        self,
        method: str,
        url: str,
        payload: Optional[Dict[str, Any]],
        headers: Dict[str, str],
    ) -> SimpleResponse:
        req_headers = dict(headers)
        data_bytes = None
        if payload is not None:
            req_headers.setdefault("Content-Type", "application/json")
            data_bytes = json_lib.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return SimpleResponse(status_code=resp.status, text=resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return SimpleResponse(status_code=e.code, text=e.read().decode("utf-8"))

    def get(self, url: str, headers: Optional[Dict[str, str]] = None):
        return self._request("GET", url, headers=headers)

    def post(
        self,
        url: str,
        json_data: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ):
        payload = json if json is not None else json_data
        return self._request("POST", url, payload=payload, headers=headers)
