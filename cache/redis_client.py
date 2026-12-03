"""Redis client and ephemeral cache connection management."""

import threading
import time
from typing import Dict, Optional, Tuple

from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("redis_client")

_RELEASE_LOCK_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class RedisManager:
    """Manages Redis connection with in-memory fallback for testing or outages."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None
        self._in_memory_store = {}
        self._in_memory_locks: Dict[str, Tuple[str, float]] = {}
        self._lock = threading.Lock()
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

    def acquire_lock(self, key: str, token: str, ttl_seconds: int = 300) -> bool:
        """Atomically acquire a distributed lock using Redis SET NX EX with in-memory fallback."""
        ttl = max(1, int(ttl_seconds))
        if self._is_connected and self._client:
            try:
                return bool(self._client.set(key, token, nx=True, ex=ttl))
            except Exception as e:
                logger.warning(f"Redis acquire_lock failed ({e}); falling back to local lock.")

        now = time.monotonic()
        with self._lock:
            existing = self._in_memory_locks.get(key)
            if existing is not None:
                _, expires_at = existing
                if expires_at > now:
                    return False
            self._in_memory_locks[key] = (token, now + ttl)
            return True

    def release_lock(self, key: str, token: str) -> bool:
        """Release a distributed lock only if held by the matching token."""
        if self._is_connected and self._client:
            try:
                return bool(self._client.eval(_RELEASE_LOCK_LUA, 1, key, token))
            except Exception as e:
                logger.warning(f"Redis release_lock failed ({e}); clearing local lock.")

        with self._lock:
            existing = self._in_memory_locks.get(key)
            if existing is not None and existing[0] == token:
                self._in_memory_locks.pop(key, None)
                return True
            return False

    def is_locked(self, key: str) -> bool:
        """Check whether a distributed lock is currently active."""
        if self._is_connected and self._client:
            try:
                return bool(self._client.exists(key))
            except Exception as e:
                logger.warning(f"Redis is_locked failed: {e}")

        now = time.monotonic()
        with self._lock:
            existing = self._in_memory_locks.get(key)
            if existing is None:
                return False
            if existing[1] <= now:
                self._in_memory_locks.pop(key, None)
                return False
            return True


_redis_manager: Optional[RedisManager] = None


def get_redis_manager() -> RedisManager:
    global _redis_manager
    if _redis_manager is None:
        _redis_manager = RedisManager()
    return _redis_manager
