"""Trace ID, Request ID, and Correlation ID context tracking."""

import uuid
from contextvars import ContextVar
from typing import Optional

_current_trace_id: ContextVar[Optional[str]] = ContextVar("current_trace_id", default=None)
_current_request_id: ContextVar[Optional[str]] = ContextVar("current_request_id", default=None)
_current_correlation_id: ContextVar[Optional[str]] = ContextVar("current_correlation_id", default=None)
_current_invoice_id: ContextVar[Optional[str]] = ContextVar("current_invoice_id", default=None)


def get_current_trace_id() -> str:
    """Retrieve or generate active trace ID (OpenTelemetry compliant 32 lowercase hex chars)."""
    trace_id = _current_trace_id.get()
    if not trace_id:
        trace_id = uuid.uuid4().hex
        _current_trace_id.set(trace_id)
    return trace_id


def set_current_trace_id(trace_id: Optional[str]) -> None:
    """Set active trace ID for current context."""
    _current_trace_id.set(trace_id)


def get_current_request_id() -> Optional[str]:
    return _current_request_id.get()


def set_current_request_id(request_id: Optional[str]) -> None:
    _current_request_id.set(request_id)


def get_current_correlation_id() -> Optional[str]:
    return _current_correlation_id.get()


def set_current_correlation_id(correlation_id: Optional[str]) -> None:
    _current_correlation_id.set(correlation_id)


def get_current_invoice_id() -> Optional[str]:
    return _current_invoice_id.get()


def set_current_invoice_id(invoice_id: Optional[str]) -> None:
    _current_invoice_id.set(invoice_id)
