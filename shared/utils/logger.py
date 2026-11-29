"""Structured JSON logging utility with trace/correlation context and secret redaction."""

import json
import logging
import sys
from typing import Any, Dict

from observability.redaction import redact_sensitive_info
from observability.tracing import (
    get_current_correlation_id,
    get_current_invoice_id,
    get_current_request_id,
    get_current_trace_id,
)
from shared.config.settings import get_settings


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with correlation IDs and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        message = redact_sensitive_info(record.getMessage())
        log_obj: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }

        trace_id = getattr(record, "trace_id", None) or get_current_trace_id()
        if trace_id:
            log_obj["trace_id"] = trace_id

        req_id = getattr(record, "request_id", None) or get_current_request_id()
        if req_id:
            log_obj["request_id"] = req_id

        corr_id = getattr(record, "correlation_id", None) or get_current_correlation_id()
        if corr_id:
            log_obj["correlation_id"] = corr_id

        inv_id = getattr(record, "invoice_id", None) or get_current_invoice_id()
        if inv_id:
            log_obj["invoice_id"] = inv_id

        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            log_obj.update(record.extra_data)

        if record.exc_info:
            log_obj["exception"] = redact_sensitive_info(self.formatException(record.exc_info))

        return json.dumps(log_obj, default=str)


def get_logger(name: str) -> logging.Logger:
    """Get configured structured logger respecting LOG_LEVEL setting."""
    logger = logging.getLogger(name)
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)
    return logger
