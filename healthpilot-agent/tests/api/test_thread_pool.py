
import pytest

from anyio import to_thread

from fastapi.testclient import TestClient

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

def test_default_thread_pool_config():

    field = type(settings).model_fields[
        "app_thread_pool_tokens"
    ]

    assert field.default == 40


# ==========================================
# 2. 验证线程池配置生效（4条）
# ==========================================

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
