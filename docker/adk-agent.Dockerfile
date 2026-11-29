FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd -m -u 1000 -s /bin/sh appuser && chown -R appuser:appuser /app

COPY --chown=appuser:appuser . /app

USER appuser

ARG AGENT_MODULE
ENV AGENT_MODULE=${AGENT_MODULE}
ARG AGENT_PORT=9001
ENV AGENT_PORT=${AGENT_PORT}

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
    CMD curl -fsS http://localhost:${AGENT_PORT}/health || exit 1

CMD ["sh", "-c", "exec python -m uvicorn ${AGENT_MODULE}:app --host 0.0.0.0 --port ${AGENT_PORT} --timeout-graceful-shutdown 15"]
