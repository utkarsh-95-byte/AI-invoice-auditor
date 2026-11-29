"""Redis client and ephemeral cache connection management."""

from typing import Optional

from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("redis_client")


class RedisManager:
    """Manages Redis connection with in-memory fallback for testing or outages."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None
        self._in_memory_store = {}
        self._is_connected = False
        self._init_connection()

    def _init_connection(self):
        try:
            import redis
            self._client = redis.Redis.from_url(
                self.settings.redis_url,
                socket_timeout=self.settings.redis_timeout_seconds,
                decode_responses=True
            )
            self._client.ping()
            self._is_connected = True
            logger.info("Connected to Redis server successfully.")
        except Exception as e:
            logger.warning(f"Redis unavailable ({e}). Using in-memory fallback cache.")
            self._client = None
            self._is_connected = False

    def get(self, key: str) -> Optional[str]:
        if self._is_connected and self._client:
            try:
                return self._client.get(key)
            except Exception as e:
                logger.warning(f"Redis get failed: {e}")
        return self._in_memory_store.get(key)

    def set(self, key: str, value: str, ex: Optional[int] = None) -> bool:
        if self._is_connected and self._client:
            try:
                self._client.set(key, value, ex=ex)
                return True
            except Exception as e:
                logger.warning(f"Redis set failed: {e}")
        self._in_memory_store[key] = value
        return True

    def delete(self, key: str) -> bool:
        if self._is_connected and self._client:
            try:
                self._client.delete(key)
                return True
            except Exception as e:
                logger.warning(f"Redis delete failed: {e}")
        self._in_memory_store.pop(key, None)
        return True

    def exists(self, key: str) -> bool:
        if self._is_connected and self._client:
            try:
                return bool(self._client.exists(key))
            except Exception as e:
                logger.warning(f"Redis exists failed: {e}")
        return key in self._in_memory_store


_redis_manager: Optional[RedisManager] = None


def get_redis_manager() -> RedisManager:
    global _redis_manager
    if _redis_manager is None:
        _redis_manager = RedisManager()
    return _redis_manager
