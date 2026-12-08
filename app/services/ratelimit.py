"""写接口限流：真实 Redis 固定窗口计数，Redis 不可用时放行（fail-open）。"""

from __future__ import annotations

import logging
import time

from redis import Redis
from redis.exceptions import RedisError

from app.config import settings
from app.errors import CrmError

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, url: str, limit: int, window_seconds: int = 60) -> None:
        self.url = url
        self.limit = limit
        self.window_seconds = window_seconds
        self._client: Redis | None = None

    def _connection(self) -> Redis:
        if self._client is None:
            self._client = Redis.from_url(
                self.url,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
        return self._client

    def check(self, key: str) -> None:
        if self.limit <= 0 or not settings.redis_enabled:
            return
        bucket = int(time.time()) // self.window_seconds
        redis_key = f"crm:lead:rl:{key}:{bucket}"
        try:
            count = int(self._connection().incr(redis_key))
            if count == 1:
                self._connection().expire(redis_key, self.window_seconds * 2)
        except (RedisError, OSError, ValueError):
            logger.warning("限流组件不可用，本次放行：key=%s", redis_key)
            return
        if count > self.limit:
            raise CrmError(
                "CRM_LEAD_RATE_LIMITED",
                "写接口调用过于频繁，请稍后再试",
                status_code=429,
                details={"limit": self.limit, "window_seconds": self.window_seconds},
            )

    def ping(self) -> bool:
        try:
            return bool(self._connection().ping())
        except (RedisError, OSError, ValueError):
            return False


limiter = RateLimiter(url=settings.redis_url, limit=settings.crm_lead_rate_limit_per_minute)
