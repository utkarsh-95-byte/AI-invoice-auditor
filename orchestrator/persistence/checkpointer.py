"""LangGraph Checkpointer supporting PostgreSQL PostgresSaver and development in-memory fallback."""

from typing import Any, Optional

from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("checkpointer")
_pool: Optional[Any] = None


def get_checkpointer():
    """Create and return a LangGraph checkpointer with durable PostgreSQL connection pooling."""
    global _pool
    settings = get_settings()
    require_durable = settings.require_durable_checkpointer or (
        settings.is_production and not settings.llm_fallback_enabled
    )

    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=settings.postgres_dsn,
            min_size=max(1, settings.postgres_pool_min_size),
            max_size=max(2, settings.postgres_pool_max_size),
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                "connect_timeout": settings.postgres_connect_timeout,
            },
            open=True,
        )
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        _pool = pool
        logger.info("LangGraph PostgresSaver initialized successfully.")
        return checkpointer
    except Exception as e:
        if require_durable:
            logger.error(f"Durable PostgreSQL checkpointer required but unavailable: {e}")
            raise RuntimeError(
                f"Durable PostgreSQL checkpointer is required in production but failed to initialize: {e}"
            ) from e
        logger.warning(f"PostgreSQL checkpointer not available ({e}). Using LangGraph MemorySaver.")
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()


def close_checkpointer() -> None:
    """Close the PostgreSQL checkpointer connection pool on shutdown."""
    global _pool
    if _pool is not None:
        try:
            _pool.close()
        except Exception as e:
            logger.warning(f"Error closing checkpointer pool: {e}")
        finally:
            _pool = None
