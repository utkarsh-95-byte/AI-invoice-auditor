"""Sensitive data redaction for observability traces."""

import re
from typing import Any, Dict

SECRET_PATTERNS = [
    (re.compile(r"(?i)(password|secret|key|token|auth)\s*[:=]\s*['\"]?([^'\"\s,]+)['\"]?"), r"\1=***REDACTED***"),
    (re.compile(r"sk-[a-zA-Z0-9_\-]{16,}"), "sk-***REDACTED***"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AKIA***REDACTED***")
]


def redact_sensitive_info(text: str) -> str:
    """Mask secrets and credentials in logged text or traces."""
    if not isinstance(text, str):
        return text
    redacted = text
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def sanitize_trace_metadata(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Sanitize metadata dictionaries before sending to observability platforms."""
    sanitized = {}
    for k, v in meta.items():
        if any(secret_word in k.lower() for secret_word in ["password", "secret", "token", "master_key"]):
            sanitized[k] = "***REDACTED***"
        elif isinstance(v, str):
            sanitized[k] = redact_sensitive_info(v)
        else:
            sanitized[k] = v
    return sanitized
