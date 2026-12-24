"""按需启用的 Redis 生命周期与 API 限流替身，不替换安全审查。"""
from unittest.mock import Mock

import pytest
from tests.shared.api_fixtures import lifespan_resources, public_key_lifecycle


@pytest.fixture
def redis_case(monkeypatch):
    """只清理由本例生成的随机前缀；不使用业务 Key 或清库命令。"""
    import os
    from types import SimpleNamespace
    from urllib.parse import urlsplit
    from uuid import uuid4
    from redis import Redis, BlockingConnectionPool
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    from app.config import settings
    from app.infrastructure import cache, rate_limiter

    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("设置 TEST_REDIS_URL 后才执行本地 Redis 集成")
    if urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail("Redis 验收只允许显式指定本机服务")
    pool = BlockingConnectionPool.from_url(url, max_connections=20, timeout=1,
        socket_connect_timeout=1, socket_timeout=1, decode_responses=True, retry=Retry(NoBackoff(), 0))
    client = Redis(connection_pool=pool)
    prefix = "healthpilot:test:" + uuid4().hex
    monkeypatch.setattr(settings, "cache_key_prefix", prefix)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(cache, "get_redis_client", lambda: client)
    monkeypatch.setattr(rate_limiter, "get_redis_client", lambda: client)
    try:
        assert client.ping()
        yield SimpleNamespace(client=client, pool=pool, prefix=prefix,
                              key=lambda name: prefix + ":" + name, url=url)
    finally:
        try:
            assert prefix.startswith("healthpilot:test:")
            for key in client.scan_iter(match=prefix + ":*", count=100):
                client.delete(key)
        finally:
            client.close()
            pool.disconnect()


@pytest.fixture
def redis_lifecycle(monkeypatch, public_key_lifecycle, lifespan_resources):
    from app import main
    ping, close = Mock(return_value=True), Mock()
    monkeypatch.setattr(main, "ping_redis", ping)
    monkeypatch.setattr(main, "close_redis", close)
    return ping, close


@pytest.fixture
def allow_global_limit(monkeypatch):
    from app.infrastructure import rate_limiter
    from app.infrastructure.rate_limiter import RateLimitResult
    check = Mock(return_value=RateLimitResult(True, 60, 59, 0))
    monkeypatch.setattr(rate_limiter, "check_global_rate_limit", check)
    monkeypatch.setattr(rate_limiter, "check_chat_rate_limit", Mock(return_value=RateLimitResult(True, 10, 9, 0)))
    return check
