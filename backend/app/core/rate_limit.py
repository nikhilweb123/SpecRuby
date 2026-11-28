"""Fixed-window rate limiting for sensitive endpoints, keyed by client IP and route.

Counters live in Redis so limits hold across API replicas. If Redis is unreachable the limiter fails open
(availability over strictness) and logs a warning; account lockout in the database still protects logins.
"""

import logging
import time

from fastapi import Request
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)
_client: Redis | None = None


def _redis() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    return _client


class RateLimitedError(AppError):
    status_code = 429
    code = "RATE_LIMITED"


def rate_limit(scope: str):
    """FastAPI dependency factory: at most AUTH_RATE_LIMIT_PER_MINUTE requests per IP per minute for `scope`."""

    def dependency(request: Request) -> None:
        limit = get_settings().auth_rate_limit_per_minute
        ip = request.client.host if request.client else "unknown"
        window = int(time.time() // 60)
        key = f"rl:{scope}:{ip}:{window}"
        try:
            pipe = _redis().pipeline()
            pipe.incr(key)
            pipe.expire(key, 120)
            count = pipe.execute()[0]
        except RedisError:
            logger.warning("rate limiter unavailable; allowing request", extra={"path": scope})
            return
        if count > limit:
            raise RateLimitedError("Too many requests. Please wait a minute and try again.")

    return dependency
