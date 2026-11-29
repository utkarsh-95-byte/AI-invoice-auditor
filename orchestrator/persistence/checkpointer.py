"""LangGraph Checkpointer supporting PostgreSQL PostgresSaver and in-memory fallback."""

from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("checkpointer")
settings = get_settings()


def get_checkpointer():
    """Create and return a LangGraph checkpointer."""
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        import psycopg
        # Test connection
        conn = psycopg.connect(settings.postgres_dsn, connect_timeout=settings.postgres_connect_timeout)
        conn.close()
        # Initialize PostgresSaver checkpointer
        checkpointer = PostgresSaver.from_conn_string(settings.postgres_dsn)
        checkpointer.setup()
        logger.info("LangGraph PostgresSaver initialized successfully.")
        return checkpointer
    except Exception as e:
        logger.warning(f"PostgreSQL checkpointer not available ({e}). Using LangGraph MemorySaver.")
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()
