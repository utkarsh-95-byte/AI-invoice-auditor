"""Health and readiness API endpoints."""

from fastapi import APIRouter, Response, status

from cache.redis_client import get_redis_manager
from orchestrator.persistence.database import get_db_manager
from shared.config.settings import get_settings
from shared.utils.http import HttpClient

router = APIRouter(prefix="", tags=["System"])
db = get_db_manager()
redis_mgr = get_redis_manager()
settings = get_settings()


@router.get("/health")
def health():
    """Liveness check for orchestrator container."""
    pg_ok = db.check_connection()
    return {
        "status": "healthy",
        "service": "agent-orchestrator",
        "postgres_connected": pg_ok,
        "redis_connected": redis_mgr._is_connected,
        "settings": {
            "app_env": settings.app_env,
            "rai_enabled": settings.rai_enabled,
        },
    }


@router.get("/ready")
def readiness(response: Response):
    """Readiness check verifying critical downstream dependencies."""
    pg_ok = db.check_connection()
    qdrant_ok = False
    try:
        with HttpClient(timeout=2.0, max_retries=0) as client:
            resp = client.get(f"{settings.qdrant_url}/healthz")
            qdrant_ok = resp.status_code == 200
    except Exception:
        qdrant_ok = False

    ready = pg_ok and qdrant_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "degraded",
        "service": "agent-orchestrator",
        "dependencies": {
            "postgres": pg_ok,
            "redis": redis_mgr._is_connected,
            "qdrant": qdrant_ok,
        },
    }
