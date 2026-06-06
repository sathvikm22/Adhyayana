"""app/core/redis.py — Shared Redis client for app-level caching."""
from __future__ import annotations

from functools import lru_cache
from typing import Optional

from loguru import logger
from redis import asyncio as aioredis  # type: ignore[import]

from app.core.config import settings


@lru_cache()
def get_redis_client() -> Optional[aioredis.Redis]:
    """
    Return a shared asyncio Redis client.

    If Redis is not available or URL is misconfigured, return None so callers
    can gracefully skip caching instead of failing the request.
    """
    url = getattr(settings, "redis_url", "redis://localhost:6379/0")
    try:
        client: aioredis.Redis = aioredis.from_url(url, decode_responses=True)
        return client
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("Redis client init failed: {}", str(e))
        return None


# Convenience alias for simple usages
redis_client = get_redis_client()

