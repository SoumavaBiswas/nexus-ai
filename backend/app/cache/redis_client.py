"""Async Redis client with graceful degradation when Redis is unavailable."""

from __future__ import annotations

import logging
from typing import Any

import redis.asyncio as aioredis

from app.core.config import Settings

logger = logging.getLogger(__name__)


class RedisClient:
    """Thin async Redis wrapper that fails gracefully for cache/rate-limit operations."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._client: aioredis.Redis | None = None

    async def connect(self) -> None:
        if self._client is None:
            self._client = aioredis.from_url(
                self._url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0,
            )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def ping(self) -> bool:
        try:
            await self.connect()
            assert self._client is not None
            return bool(await self._client.ping())
        except Exception as exc:
            logger.warning("Redis ping failed: %s", type(exc).__name__)
            return False

    async def get(self, key: str) -> str | None:
        try:
            await self.connect()
            assert self._client is not None
            return await self._client.get(key)
        except Exception as exc:
            logger.warning("Redis GET failed for key=%s: %s", key, type(exc).__name__)
            return None

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        try:
            await self.connect()
            assert self._client is not None
            await self._client.set(key, value, ex=ex)
            return True
        except Exception as exc:
            logger.warning("Redis SET failed for key=%s: %s", key, type(exc).__name__)
            return False

    async def delete(self, key: str) -> bool:
        try:
            await self.connect()
            assert self._client is not None
            await self._client.delete(key)
            return True
        except Exception as exc:
            logger.warning("Redis DELETE failed for key=%s: %s", key, type(exc).__name__)
            return False

    async def check_rate_limit(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Fixed-window rate limit check. Returns (allowed, remaining).

        If Redis is unavailable, degrades gracefully by allowing the request.
        """
        try:
            await self.connect()
            assert self._client is not None
            pipe = self._client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            results: list[Any] = await pipe.execute()
            current = int(results[0])
            remaining = max(0, limit - current)
            return current <= limit, remaining
        except Exception as exc:
            logger.warning("Redis rate limit degraded (allowing request): %s", type(exc).__name__)
            return True, limit


def create_redis_client(settings: Settings) -> RedisClient:
    return RedisClient(settings.redis_url)
