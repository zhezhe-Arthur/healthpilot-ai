
from unittest.mock import Mock

import pytest

from anyio import to_thread
from fastapi import FastAPI
from fastapi.testclient import TestClient

from redis.exceptions import ConnectionError

import app.main as main


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def redis_mocks(monkeypatch):

    # 模拟 Redis 健康检查
    ping = Mock(return_value=True)

    # 模拟 Redis 资源关闭
    close = Mock()

    monkeypatch.setattr(
        main,
        "ping_redis",
        ping,
    )

    monkeypatch.setattr(
        main,
        "close_redis",
        close,
    )

    return ping, close


@pytest.fixture
def app():

    # 只测试生命周期，不加载业务路由
    return FastAPI(lifespan=main.lifespan)


# ==========================================
# 1. 启动时检查 Redis
# ==========================================

def test_startup_ping(app, redis_mocks):

    ping, close = redis_mocks

    with TestClient(app):

        ping.assert_called_once()

        close.assert_not_called()


# ==========================================
# 2. 关闭时释放 Redis
# ==========================================

def test_shutdown_close(app, redis_mocks):

    ping, close = redis_mocks

    with TestClient(app):

        close.assert_not_called()

    close.assert_called_once()


# ==========================================
# 3. Redis 不可用时仍然允许启动
# ==========================================

def test_redis_unavailable(app, redis_mocks):

    ping, close = redis_mocks

    ping.side_effect = ConnectionError(
        "Redis unavailable"
    )

    # Redis 不可用，但应用仍可运行
    with TestClient(app):

        ping.assert_called_once()

    close.assert_called_once()


# ==========================================
# 4. Redis 健康检查返回 False
# ==========================================

def test_ping_false(app, redis_mocks):

    ping, close = redis_mocks

    ping.return_value = False

    with TestClient(app):

        ping.assert_called_once()

    close.assert_called_once()


# ==========================================
# 5. 验证线程池容量设置和恢复
# ==========================================

@pytest.mark.anyio
async def test_thread_pool_restore(redis_mocks):

    limiter = to_thread.current_default_thread_limiter()

    original = limiter.total_tokens

    async with main.lifespan(FastAPI()):

        assert (
            limiter.total_tokens
            == main.settings.app_thread_pool_tokens
        )

    assert limiter.total_tokens == original


# ==========================================
# 6. Redis 关闭失败仍然恢复线程池
# ==========================================

@pytest.mark.anyio
async def test_restore_after_close_error(
    redis_mocks,
):

    ping, close = redis_mocks

    close.side_effect = RuntimeError(
        "Redis close failed"
    )

    limiter = to_thread.current_default_thread_limiter()

    original = limiter.total_tokens

    with pytest.raises(RuntimeError):

        async with main.lifespan(FastAPI()):

            pass

    assert limiter.total_tokens == original


# ==========================================
# 指定异步测试后端
# ==========================================

@pytest.fixture
def anyio_backend():

    return "asyncio"
