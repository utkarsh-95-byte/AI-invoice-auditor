"""LangFuse observability client and tracing utilities."""

import hashlib
import os
from typing import Any, Dict, Optional

from observability.redaction import sanitize_trace_metadata
from observability.tracing import get_current_trace_id
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("observability")


def ensure_otel_trace_id(tid: str) -> str:
    """Ensure trace ID conforms to OpenTelemetry 32-character lowercase hex format."""
    clean = str(tid or "").strip().replace("-", "").lower()
    if len(clean) == 32 and all(c in "0123456789abcdef" for c in clean):
        return clean
    return hashlib.md5(str(tid or "").encode("utf-8")).hexdigest()


class LangFuseTracker:
    """Wrapper around LangFuse for logging traces, spans, and metrics."""

    def __init__(self):
        self.settings = get_settings()

        # Robustly parse keys and host, stripping any wrapping quotes
        raw_pub = str(os.getenv("LANGFUSE_PUBLIC_KEY") or self.settings.langfuse_public_key or "").strip("\"'").strip()
        raw_sec = str(os.getenv("LANGFUSE_SECRET_KEY") or self.settings.langfuse_secret_key or "").strip("\"'").strip()
        raw_host = str(os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or self.settings.langfuse_base_url or self.settings.langfuse_host or "https://cloud.langfuse.com").strip("\"'").strip()

        raw_enabled = os.getenv("LANGFUSE_ENABLED")
        if raw_enabled is not None:
            enabled_flag = str(raw_enabled).lower() in ("true", "1", "yes")
        else:
            enabled_flag = bool(self.settings.langfuse_enabled)

        self.public_key = raw_pub
        self.secret_key = raw_sec
        self.host = raw_host
        self.enabled = enabled_flag and bool(self.public_key) and bool(self.secret_key)
        self.client = None

        if self.enabled:
            try:
                from langfuse import Langfuse
                self.client = Langfuse(
                    public_key=self.public_key,
                    secret_key=self.secret_key,
                    host=self.host
                )
                logger.info(f"LangFuse client initialized successfully (host={self.host}).")
            except Exception as e:
                logger.warning(f"Could not initialize LangFuse client: {e}. Falling back to structured logs.")
                self.enabled = False

    def trace_event(self, name: str, metadata: Optional[Dict[str, Any]] = None, level: str = "DEFAULT"):
        """Record a trace event."""
        meta = sanitize_trace_metadata(metadata or {})
        trace_id = get_current_trace_id()
        otel_tid = ensure_otel_trace_id(trace_id)
        if self.enabled and self.client:
            try:
                if hasattr(self.client, "create_event"):
                    self.client.create_event(
                        trace_context={"trace_id": otel_tid},
                        name=name,
                        metadata=meta,
                        level=level if level in ("DEBUG", "DEFAULT", "WARNING", "ERROR") else "DEFAULT"
                    )
                elif hasattr(self.client, "trace"):
                    self.client.trace(
                        id=otel_tid,
                        name=name,
                        metadata=meta
                    )
                self.client.flush()
            except Exception as e:
                logger.warning(f"LangFuse trace failed: {e}")
        else:
            logger.info(f"[TraceEvent] id={otel_tid} name={name} meta={meta}")

    def log_score(self, name: str, value: float, comment: Optional[str] = None):
        """Log an evaluation score (e.g. Groundedness, Relevance)."""
        trace_id = get_current_trace_id()
        otel_tid = ensure_otel_trace_id(trace_id)
        if self.enabled and self.client:
            try:
                if hasattr(self.client, "create_score"):
                    self.client.create_score(
                        trace_id=otel_tid,
                        name=name,
                        value=float(value),
                        comment=comment
                    )
                elif hasattr(self.client, "score"):
                    self.client.score(
                        trace_id=otel_tid,
                        name=name,
                        value=float(value),
                        comment=comment
                    )
                self.client.flush()
            except Exception as e:
                logger.warning(f"LangFuse score failed: {e}")
        else:
            logger.info(f"[Score] trace_id={otel_tid} name={name} value={value} comment={comment}")

    def get_trace_url(self, trace_id: Optional[str] = None) -> Optional[str]:
        """Return direct Web UI URL to trace in Langfuse."""
        if not self.enabled or not self.client:
            return None
        tid = ensure_otel_trace_id(trace_id or get_current_trace_id())
        try:
            if hasattr(self.client, "get_trace_url"):
                return self.client.get_trace_url(trace_id=tid)
        except Exception:
            pass
        return None

    def flush(self):
        """Flush pending events to Langfuse."""
        if self.enabled and self.client:
            try:
                self.client.flush()
            except Exception as e:
                logger.debug(f"LangFuse flush failed: {e}")


_tracker: Optional[LangFuseTracker] = None


def get_tracker() -> LangFuseTracker:
    global _tracker
    if _tracker is None:
        _tracker = LangFuseTracker()
    return _tracker
