FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    LITELLM_TELEMETRY_DISABLED=true \
    LITELLM_MODE=PRODUCTION \
    NO_DOCS=True \
    MALLOC_ARENA_MAX=2

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "litellm[proxy]>=1.40.0" "uvicorn>=0.30.0,<0.35.0"

RUN useradd -m -u 1000 -s /bin/sh litellmuser && \
    chown -R litellmuser:litellmuser /app

COPY --chown=litellmuser:litellmuser litellm/config.yaml /app/config.yaml

USER litellmuser

EXPOSE 4000

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
    CMD curl -fsS http://localhost:4000/health/liveliness || exit 1

CMD ["litellm", "--config", "/app/config.yaml", "--port", "4000", "--host", "0.0.0.0"]
