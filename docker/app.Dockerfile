# ==============================================================================
# Multi-stage Dockerfile for AI Invoice Auditor Python Services
# Supports linux/amd64 and linux/arm64
# ==============================================================================

FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir --upgrade pip "setuptools>=84.1.0" && \
    pip install --no-cache-dir -r /build/requirements.txt


FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Install only required runtime OS packages (OCR + PDF rendering + healthcheck curl)
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-deu \
    tesseract-ocr-spa \
    poppler-utils \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy pre-built virtual environment from builder
COPY --from=builder /opt/venv /opt/venv

# Create non-root user and writable storage directories
RUN useradd -m -u 1000 -s /bin/sh appuser && \
    mkdir -p /app/storage/incoming /app/storage/processed /app/storage/reports && \
    chown -R appuser:appuser /app

# Copy application code with proper ownership (avoids duplicate chown layer)
COPY --chown=appuser:appuser . /app

USER appuser

EXPOSE 8000

STOPSIGNAL SIGTERM

CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "15"]
