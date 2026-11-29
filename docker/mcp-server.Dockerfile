FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-deu \
    tesseract-ocr-spa \
    poppler-utils \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd -m -u 1000 -s /bin/sh appuser && \
    mkdir -p /app/storage/incoming /app/storage/reports && \
    chown -R appuser:appuser /app

COPY --chown=appuser:appuser . /app

USER appuser

ARG MCP_MODULE
ENV MCP_MODULE=${MCP_MODULE}
ARG MCP_PORT=8101
ENV MCP_PORT=${MCP_PORT}

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
    CMD curl -fsS http://localhost:${MCP_PORT}/health || exit 1

CMD ["sh", "-c", "exec python -m uvicorn ${MCP_MODULE}:app --host 0.0.0.0 --port ${MCP_PORT} --timeout-graceful-shutdown 15"]
