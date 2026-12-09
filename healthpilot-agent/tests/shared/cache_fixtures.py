"""线程安全的字典缓存替身，仅用于不需要 Redis 协议的单元测试。"""
from threading import Lock

import pytest


class MemoryRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            return self.values.get(key)

    def set(self, key, value, *, ex):
        with self.lock:
            self.values[key] = value
            self.ttls[key] = ex
        return True

    def delete(self, key):
        with self.lock:
            return int(self.values.pop(key, None) is not None)


@pytest.fixture
def memory_redis(monkeypatch):
    from app.infrastructure import cache
    client = MemoryRedis()
    monkeypatch.setattr(cache, "get_redis_client", lambda: client)
    return client
