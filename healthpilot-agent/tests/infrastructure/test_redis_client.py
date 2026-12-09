
from unittest.mock import Mock

import pytest

from redis import BlockingConnectionPool
from redis.exceptions import ConnectionError

from app.infrastructure import redis_client as module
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
