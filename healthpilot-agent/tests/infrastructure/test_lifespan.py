
from unittest.mock import Mock

import pytest

from anyio import to_thread
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.shared.redis_fixtures import redis_case


def test_cancelled_lifespan_still_closes_redis(redis_mocks):
    import anyio

    async def scenario():
        limiter = to_thread.current_default_thread_limiter()
        original = limiter.total_tokens
        with anyio.CancelScope() as scope:
            application = FastAPI()
            async with main.lifespan(application):
                client = application.state.java_business_client
                scope.cancel()
        assert client._client.is_closed
        assert application.state.java_business_client is None
        redis_mocks[1].assert_called_once()
        assert limiter.total_tokens == original

    anyio.run(scenario)


@pytest.mark.redis
def test_real_lifespan_closes_pool_and_can_restart(redis_case, monkeypatch, lifespan_resources):
    from app.infrastructure import redis_client as module
    monkeypatch.setattr(module, "redis_client", redis_case.client)
    monkeypatch.setattr(module, "redis_pool", redis_case.pool)
    for _ in range(2):
        with TestClient(main.create_app()) as client:
            assert client.get("/health").status_code == 200
            assert redis_case.client.ping()
            connections = list(redis_case.pool._connections)
            assert any(connection._sock is not None for connection in connections)
        assert all(connection._sock is None for connection in connections)

from redis.exceptions import ConnectionError

import app.main as main


# ==========================================
# 公共测试环境
# ==========================================

from tests.shared.redis_fixtures import redis_lifecycle as redis_mocks

@pytest.fixture
def app():

    # 只测试生命周期，不加载业务路由
    return FastAPI(lifespan=main.lifespan)


# ==========================================
# 1. 启动时检查 Redis
# ==========================================

def test_restart_has_fresh_client_and_no_shared_identity(redis_mocks, lifespan_resources):
    application = main.create_app()
    previous = previous_agent = None
    for _ in range(2):
        with TestClient(application) as http:
            current = application.state.java_business_client
            assert current is not previous and not current._client.is_closed
            state = application.state
            assert set(state._state) == {
                "java_business_client", "checkpointer", "health_agent",
                "safe_checkpoint_registry", "thread_ownership_repository", "environment_service",
                "pending_interrupt_repository",
            }
            assert state.health_agent is not previous_agent
            assert state.health_agent.checkpointer is state.checkpointer
            lifespan_resources.agent_factory.assert_called_with(state.checkpointer, enable_memory_hitl=True)
            lifespan_resources.pending_factory.assert_called_with(engine=lifespan_resources.engine)
            assert state.pending_interrupt_repository is lifespan_resources.pending_factory.return_value
            lifespan_resources.safe_factory.assert_called_with(engine=lifespan_resources.engine)
            lifespan_resources.owner_factory.assert_called_with(engine=lifespan_resources.engine)
            assert state.thread_ownership_repository is lifespan_resources.owner_factory.return_value
            assert state.environment_service is lifespan_resources.environment
            previous_agent = state.health_agent
            assert "authorization" not in current._client.headers
            assert "x-user-delegation" not in current._client.headers
            assert http.get("/health").status_code == 200
        assert current._client.is_closed and application.state.java_business_client is None
        assert all(value is None for value in application.state._state.values())
        previous = current
    assert lifespan_resources.events == ["environment", "checkpointer"] * 2


@pytest.mark.anyio
async def test_java_close_failure_still_closes_redis_and_restores_capacity(app, redis_mocks, monkeypatch):
    original = to_thread.current_default_thread_limiter().total_tokens
    client = Mock()
    client.close.side_effect = RuntimeError("close failed")
    monkeypatch.setattr(main, "JavaBusinessClient", lambda: client)
    with pytest.raises(RuntimeError, match="close failed"):
        async with main.lifespan(app):
            assert app.state.java_business_client is client
    redis_mocks[1].assert_called_once()
    assert app.state.java_business_client is None
    assert to_thread.current_default_thread_limiter().total_tokens == original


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






from app.config import settings

from app.main import create_app


# ==========================================
# 公共测试工具
# ==========================================

def create_test_app():
    """
    创建包含线程池检测接口的测试应用。

    检测接口仅存在于测试应用中，
    不会注册到正式生产应用。
    """

    app = create_app()

    @app.get("/test/thread-pool")
    async def get_thread_pool():

        limiter = (
            to_thread.current_default_thread_limiter()
        )

        return {
            "total_tokens": limiter.total_tokens
        }

    return app


# ==========================================
# 1. 验证默认配置
# ==========================================

@pytest.mark.usefixtures("redis_mocks")
def test_default_thread_pool_config():

    field = type(settings).model_fields[
        "app_thread_pool_tokens"
    ]

    assert field.default == 40


# ==========================================
# 2. 验证线程池配置生效（4条）
# ==========================================

@pytest.mark.usefixtures("redis_mocks")
@pytest.mark.parametrize(
    "tokens",
    [1, 40, 100, 200],
)
def test_thread_pool_capacity(
    monkeypatch,
    tokens,
):

    # 修改测试环境配置
    monkeypatch.setattr(
        settings,
        "app_thread_pool_tokens",
        tokens,
    )

    app = create_test_app()

    # 使用 with 确保 lifespan 被执行
    with TestClient(app) as client:

        response = client.get(
            "/test/thread-pool"
        )

        assert response.status_code == 200

        payload = response.json()

        # 验证实际容量，而不是仅验证配置值
        assert payload["total_tokens"] == tokens

        print(
            f"\n配置容量：{tokens}，"
            f"实际容量：{payload['total_tokens']}"
        )


# ==========================================
# 3. 无效容量配置（3条）
# ==========================================

@pytest.mark.usefixtures("redis_mocks")
@pytest.mark.parametrize(
    "tokens",
    [0, -1, 501],
)
def test_invalid_thread_pool_config(tokens):

    from pydantic import ValidationError

    # 使用当前有效配置创建独立配置对象
    config = settings.model_dump()

    config["app_thread_pool_tokens"] = tokens

    # 验证无效配置不能通过 Pydantic 校验
    with pytest.raises(ValidationError):

        type(settings).model_validate(config)


# ==========================================
# 4. 扩容后健康检查仍然可用
# ==========================================

@pytest.mark.usefixtures("redis_mocks")
def test_health_after_thread_pool_config(
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "app_thread_pool_tokens",
        100,
    )

    app = create_app()

    with TestClient(app) as client:

        response = client.get("/health")

        assert response.status_code == 200

        assert response.json()["status"] == "ok"


# ==========================================
# 5. 关闭应用后恢复原始容量
# ==========================================

@pytest.mark.usefixtures("redis_mocks")
def test_thread_pool_restored(monkeypatch):

    import asyncio

    monkeypatch.setattr(
        settings,
        "app_thread_pool_tokens",
        100,
    )

    async def verify():

        limiter = (
            to_thread.current_default_thread_limiter()
        )

        original_tokens = limiter.total_tokens

        app = create_app()

        # 在同一个异步运行环境中验证生命周期
        async with app.router.lifespan_context(app):

            assert limiter.total_tokens == 100

        # lifespan 结束后恢复原始配置
        assert limiter.total_tokens == original_tokens

    asyncio.run(verify())

from tests.shared.api_fixtures import lifespan_resources, public_key_lifecycle
pytestmark = pytest.mark.usefixtures("public_key_lifecycle")
