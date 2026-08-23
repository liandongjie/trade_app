import threading
import time
from contextlib import contextmanager
from typing import Iterator
from uuid import uuid4


class MemoryLockManager:
    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def acquire(self, key: str, timeout: float = 10.0) -> bool:
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        return lock.acquire(timeout=timeout)

    def release(self, key: str) -> None:
        with self._guard:
            lock = self._locks.get(key)
        if lock is not None:
            lock.release()


class RedisLockManager:
    def __init__(self, url: str) -> None:
        import redis  # type: ignore

        self._client = redis.Redis.from_url(url, decode_responses=True)
        self._owners: dict[str, str] = {}

    def acquire(self, key: str, timeout: float = 10.0) -> bool:
        deadline = time.monotonic() + timeout
        owner = uuid4().hex
        while time.monotonic() < deadline:
            if self._client.set(f"lock:{key}", owner, nx=True, px=30000):
                self._owners[key] = owner
                return True
            time.sleep(0.05)
        return False

    def release(self, key: str) -> None:
        owner = self._owners.pop(key, None)
        if owner is None:
            return
        # 比较和删除必须原子完成，过期后的旧 owner 不能误删新 owner 的锁。
        self._client.eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end",
            1,
            f"lock:{key}",
            owner,
        )


_memory_lock_manager = MemoryLockManager()


def get_lock_manager(settings) -> MemoryLockManager | RedisLockManager:
    if settings.redis_url:
        try:
            return RedisLockManager(settings.redis_url)
        except ImportError:
            return _memory_lock_manager
    return _memory_lock_manager


@contextmanager
def scoped_lock(settings, key: str, timeout: float = 10.0) -> Iterator[None]:
    manager = get_lock_manager(settings)
    acquired = manager.acquire(key, timeout=timeout)
    if not acquired:
        raise TimeoutError(f"获取锁超时: {key}")
    try:
        yield
    finally:
        manager.release(key)
