import threading
import time
from types import SimpleNamespace

from app.services.lock import RedisLockManager, get_lock_manager, scoped_lock


def test_memory_lock_is_shared_and_serializes_same_key():
    settings = SimpleNamespace(redis_url="")
    assert get_lock_manager(settings) is get_lock_manager(settings)
    barrier = threading.Barrier(2)
    state_guard = threading.Lock()
    active = 0
    max_active = 0

    def worker() -> None:
        nonlocal active, max_active
        barrier.wait()
        with scoped_lock(settings, "same-key"):
            with state_guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with state_guard:
                active -= 1

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max_active == 1


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set(self, key: str, value: str, *, nx: bool, px: int) -> bool:
        assert nx is True
        assert px == 30000
        if key in self.values:
            return False
        self.values[key] = value
        return True

    def eval(self, _script: str, _keys: int, key: str, owner: str) -> int:
        if self.values.get(key) != owner:
            return 0
        del self.values[key]
        return 1


def test_redis_old_owner_cannot_delete_new_owner_lock():
    manager = RedisLockManager.__new__(RedisLockManager)
    manager._client = _FakeRedis()
    manager._owners = {}

    assert manager.acquire("basket", timeout=0.1)
    manager._client.values["lock:basket"] = "new-owner-after-expiry"
    manager.release("basket")

    assert manager._client.values["lock:basket"] == "new-owner-after-expiry"
