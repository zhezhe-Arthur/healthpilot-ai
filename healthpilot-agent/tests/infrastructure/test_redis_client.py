
from unittest.mock import Mock

import pytest

from redis import BlockingConnectionPool
from redis.exceptions import ConnectionError

from app.infrastructure import redis_client as module
from tests.shared.redis_fixtures import redis_case


def test_mutating_commands_have_no_automatic_retry():
    connection = module.redis_pool.make_connection()
    try:
        assert connection.retry.get_retries() == 0
    finally:
        connection.disconnect()


@pytest.mark.redis
def test_pool_wait_timeout_and_recovery(redis_case):
    from redis import BlockingConnectionPool, Redis
    from redis.exceptions import ConnectionError
    from redis.retry import Retry
    from redis.backoff import NoBackoff
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from queue import LifoQueue

    waiting = Event()

    class ObservedQueue(LifoQueue):
        def get(self, *args, **kwargs):
            if self.empty():
                waiting.set()
            return super().get(*args, **kwargs)

    pool = BlockingConnectionPool.from_url(redis_case.url, max_connections=1, timeout=0.05,
        socket_connect_timeout=1, socket_timeout=1, queue_class=ObservedQueue, retry=Retry(NoBackoff(), 0))
    client = Redis(connection_pool=pool)
    held = pool.get_connection()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            task = executor.submit(client.ping)
            assert waiting.wait(2)
            with pytest.raises(ConnectionError, match="No connection available"):
                task.result(2)
        pool.release(held)
        held = None
        assert client.ping()
    finally:
        if held is not None:
            pool.release(held)
        client.close()
        pool.disconnect()
from app.config import settings


# ==========================================
# 1. 客户端重复获取时返回同一个对象
# ==========================================

def test_shared_client():

    client1 = module.get_redis_client()
    client2 = module.get_redis_client()

    assert client1 is client2


# ==========================================
# 2. 客户端使用共享连接池
# ==========================================

def test_shared_pool():

    client = module.get_redis_client()

    assert (
        client.connection_pool
        is module.redis_pool
    )


# ==========================================
# 3. 验证连接池类型
# ==========================================

def test_pool_type():

    assert isinstance(
        module.redis_pool,
        BlockingConnectionPool,
    )


# ==========================================
# 4. 验证最大连接池容量
# ==========================================

def test_pool_capacity():

    assert (
        module.redis_pool.max_connections
        == settings.redis_max_connections
    )


# ==========================================
# 5. 验证排队超时配置
# ==========================================

def test_pool_timeout():

    assert (
        module.redis_pool.timeout
        == settings.redis_pool_timeout
    )


# ==========================================
# 6. Redis 正常连接
# ==========================================

def test_ping_success(monkeypatch):

    mock_client = Mock()
    mock_client.ping.return_value = True

    monkeypatch.setattr(
        module,
        "redis_client",
        mock_client,
    )

    assert module.ping_redis() is True

    mock_client.ping.assert_called_once()


# ==========================================
# 7. Redis 连接失败
# ==========================================

def test_ping_failure(monkeypatch):

    mock_client = Mock()

    mock_client.ping.side_effect = (
        ConnectionError("Redis unavailable")
    )

    monkeypatch.setattr(
        module,
        "redis_client",
        mock_client,
    )

    with pytest.raises(ConnectionError):

        module.ping_redis()


# ==========================================
# 8. 关闭客户端及连接池
# ==========================================

def test_close_redis(monkeypatch):

    mock_client = Mock()
    mock_pool = Mock()

    monkeypatch.setattr(
        module,
        "redis_client",
        mock_client,
    )

    monkeypatch.setattr(
        module,
        "redis_pool",
        mock_pool,
    )

    module.close_redis()

    mock_client.close.assert_called_once()
    mock_pool.disconnect.assert_called_once()


# ==========================================
# 9. 客户端关闭异常时仍释放连接池
# ==========================================

def test_close_after_error(monkeypatch):

    mock_client = Mock()
    mock_pool = Mock()

    mock_client.close.side_effect = (
        RuntimeError("close failed")
    )

    monkeypatch.setattr(
        module,
        "redis_client",
        mock_client,
    )

    monkeypatch.setattr(
        module,
        "redis_pool",
        mock_pool,
    )

    with pytest.raises(RuntimeError):

        module.close_redis()

    mock_pool.disconnect.assert_called_once()
