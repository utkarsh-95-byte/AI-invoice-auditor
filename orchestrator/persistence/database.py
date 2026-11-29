"""PostgreSQL persistence connection management with optional connection pooling."""

from contextlib import contextmanager
from typing import Any, Generator, Optional

from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("persistence_database")


class DatabaseManager:
    """Manages connections to PostgreSQL with pooling when psycopg_pool is available."""

    def __init__(self):
        self.settings = get_settings()
        self._pool: Optional[Any] = None
        self._pool_init_attempted = False

    def _get_pool(self):
        if not self._pool_init_attempted:
            self._pool_init_attempted = True
            try:
                from psycopg_pool import ConnectionPool
                self._pool = ConnectionPool(
                    conninfo=self.settings.postgres_dsn,
                    min_size=self.settings.postgres_pool_min_size,
                    max_size=self.settings.postgres_pool_max_size,
                    timeout=self.settings.postgres_connect_timeout,
                    open=True,
                )
                logger.info("PostgreSQL connection pool initialized.")
            except Exception as e:
                logger.debug(f"psycopg_pool unavailable or init failed ({e}); using direct connections.")
                self._pool = None
        return self._pool

    def check_connection(self) -> bool:
        """Test PostgreSQL availability."""
        try:
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    return True
        except Exception as e:
            logger.debug(f"PostgreSQL connection check failed: {e}")
            return False

    @contextmanager
    def get_connection(self) -> Generator[Any, None, None]:
        """Context manager for acquiring PostgreSQL connection."""
        pool = self._get_pool()
        if pool is not None:
            with pool.connection() as conn:
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
            return

        import psycopg
        conn = psycopg.connect(
            self.settings.postgres_dsn,
            connect_timeout=self.settings.postgres_connect_timeout,
        )
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def close(self) -> None:
        """Close connection pool on graceful shutdown."""
        if self._pool is not None:
            try:
                self._pool.close()
                logger.info("PostgreSQL connection pool closed.")
            except Exception as e:
                logger.warning(f"Error closing PostgreSQL pool: {e}")
            finally:
                self._pool = None


_db_manager = DatabaseManager()


def get_db_manager() -> DatabaseManager:
    return _db_manager
