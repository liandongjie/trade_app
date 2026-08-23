import threading
import time
from typing import Any


class MemoryCache:
    """进程内 TTL 缓存：无外部依赖，单进程 Demo 的默认后端。"""

    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= time.monotonic():
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any, ttl: int = 300) -> None:
        with self._lock:
            self._data[key] = (time.monotonic() + ttl, value)

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class RedisCache:
    """Redis 后端：配置 REDIS_URL 后启用，需要 redis 包。"""

    def __init__(self, url: str) -> None:
        import redis  # type: ignore

        self._client = redis.Redis.from_url(url, decode_responses=True)

    def get(self, key: str) -> Any | None:
        import json

        raw = self._client.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return None

    def set(self, key: str, value: Any, ttl: int = 300) -> None:
        import json

        self._client.set(key, json.dumps(value, ensure_ascii=False), ex=ttl)

    def delete(self, key: str) -> None:
        self._client.delete(key)

    def clear(self) -> None:
        for key in self._client.scan_iter("trade_app:*"):
            self._client.delete(key)


def get_cache(settings) -> MemoryCache | RedisCache:
    if settings.cache_enabled and settings.redis_url:
        try:
            return RedisCache(settings.redis_url)
        except ImportError:
            return MemoryCache()
    return MemoryCache()
