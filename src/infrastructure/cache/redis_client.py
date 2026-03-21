import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.domain.interfaces import CachePort

logger = logging.getLogger(__name__)


class RedisCache(CachePort):
    """Redis-backed cache implementation.

    Uses JSON serialisation (never pickle) for safety.
    Cache keys are namespaced with a version prefix (e.g. dict:v1:{word})
    so the entire namespace can be invalidated by bumping the version in code
    without needing a Redis FLUSHDB.

    Graceful degradation: is_available() wraps PING in try/except so that a
    Redis outage returns False instead of raising — callers can choose to
    proceed without caching rather than failing hard.
    """

    def __init__(self, redis_url: str) -> None:
        self._client: Redis = Redis.from_url(
            redis_url,
            decode_responses=True,  # always return str, never bytes
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    async def get(self, key: str) -> str | None:
        try:
            return await self._client.get(key)
        except RedisError as exc:
            logger.warning("Redis GET failed for key=%s: %s", key, exc)
            return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        try:
            await self._client.setex(key, ttl_seconds, value)
        except RedisError as exc:
            logger.warning("Redis SET failed for key=%s: %s", key, exc)

    async def is_available(self) -> bool:
        try:
            await self._client.ping()
            return True
        except (RedisError, ConnectionError, TimeoutError):
            return False

    async def close(self) -> None:
        await self._client.aclose()
