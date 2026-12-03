"""FastAPI Agent Orchestrator Main Entrypoint."""

import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from observability.tracing import (
    set_current_correlation_id,
    set_current_request_id,
    set_current_trace_id,
)
from orchestrator.api.feedback import router as feedback_router
from orchestrator.api.health import router as health_router
from orchestrator.api.invoices import router as invoices_router
from orchestrator.api.rag import router as rag_router
from orchestrator.api.reports import router as reports_router
from orchestrator.persistence.checkpointer import close_checkpointer
from orchestrator.persistence.database import get_db_manager
from orchestrator.services.invoice_processor import get_invoice_processor
from orchestrator.watcher import InvoiceWatcher
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("orchestrator_main")
settings = get_settings()

watcher = InvoiceWatcher()

# Simple in-memory sliding window rate limiter for expensive endpoints
_rate_limit_buckets: dict = defaultdict(deque)
_rate_limit_lock = Lock()
_RATE_LIMITED_PATHS = ("/invoices/upload", "/query")


def _check_rate_limit(client_ip: str, path: str) -> bool:
    if not any(path.startswith(p) for p in _RATE_LIMITED_PATHS):
        return True
    limit = max(1, settings.rate_limit_rpm)
    now = time.monotonic()
    key = f"{client_ip}:{path}"
    with _rate_limit_lock:
        bucket = _rate_limit_buckets[key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    logger.info(
        "Initializing AI Invoice Auditor Orchestrator...",
        extra={"extra_data": {"app_env": settings.app_env, "debug": settings.debug}},
    )
    startup_warnings = settings.validate_startup()
    for w in startup_warnings:
        logger.warning(f"Startup configuration warning: {w}")

    processor = get_invoice_processor()
    processor.register_watcher(watcher)
    try:
        recovered = processor.recover_interrupted_jobs()
        if recovered:
            logger.info(f"Recovered {len(recovered)} interrupted invoice job(s) on startup.")
    except Exception as e:
        logger.warning(f"Startup interrupted-job recovery failed: {e}")

    watcher.start()
    try:
        import asyncio

        from orchestrator.graph.rag_graph.indexing import IndexingAgent
        asyncio.get_event_loop().run_in_executor(None, IndexingAgent().recover_index_from_postgres)
    except Exception as e:
        logger.debug(f"Startup Qdrant recovery skipped/failed: {e}")

    yield

    logger.info("Shutting down AI Invoice Auditor Orchestrator...")
    watcher.stop()
    processor.shutdown(wait=False)
    close_checkpointer()
    get_db_manager().close()


app = FastAPI(
    title="AI Invoice Auditor - Orchestrator",
    version="1.0.0",
    description="Centralized Agent Orchestrator combining LangGraph, Google ADK, A2A, and MCP.",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    lifespan=lifespan,
)

cors_origins = settings.cors_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials="*" not in cors_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID", "X-Correlation-ID", "X-Trace-ID"],
)


@app.middleware("http")
async def security_and_tracing_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    correlation_id = request.headers.get("X-Correlation-ID") or request_id
    trace_id = request.headers.get("X-Trace-ID") or uuid.uuid4().hex

    set_current_request_id(request_id)
    set_current_correlation_id(correlation_id)
    set_current_trace_id(trace_id)

    # Optional API key enforcement when API_AUTH_KEY is configured
    if settings.api_auth_key and request.url.path not in ("/health", "/ready", "/docs", "/redoc", "/openapi.json"):
        provided_key = request.headers.get("X-API-Key")
        if provided_key != settings.api_auth_key:
            return JSONResponse(
                status_code=401,
                content={"error": "Unauthorized", "detail": "Invalid or missing X-API-Key.", "request_id": request_id},
            )

    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip, request.url.path):
        return JSONResponse(
            status_code=429,
            content={"error": "Too Many Requests", "detail": "Rate limit exceeded.", "request_id": request_id},
        )

    start = time.monotonic()
    response = await call_next(request)
    duration_ms = round((time.monotonic() - start) * 1000, 2)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Correlation-ID"] = correlation_id
    response.headers["X-Trace-ID"] = trace_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"

    if request.url.path not in ("/health", "/ready"):
        logger.info(
            f"{request.method} {request.url.path} -> {response.status_code}",
            extra={"extra_data": {"method": request.method, "path": request.url.path, "status_code": response.status_code, "duration_ms": duration_ms}},
        )
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled exception on {request.method} {request.url.path}: {exc}")
    detail = "Internal server error" if settings.is_production else str(exc)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal Server Error", "detail": detail},
    )


# Include API Routers
app.include_router(health_router)
app.include_router(invoices_router)
app.include_router(feedback_router)
app.include_router(rag_router)
app.include_router(reports_router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
