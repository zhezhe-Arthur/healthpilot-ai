
from unittest.mock import Mock

import pytest

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.infrastructure import rate_limiter as rl


# ==========================================
# 一、公共 Mock 环境
# ==========================================

@pytest.fixture
def redis_mock(monkeypatch):
    """
    模拟 Redis 客户端。

    所有基础限流测试均不依赖真实 Redis。
    """

    client = Mock()

    monkeypatch.setattr(
        rl,
        "get_redis_client",
        lambda: client,
    )

    return client


@pytest.fixture
def layered_limit_mocks(monkeypatch):
    """
    模拟用户级限流和全局限流。

    默认两层限流均允许通过。
    """

    user_mock = Mock(
        return_value=rl.RateLimitResult(
            allowed=True,
            limit=10,
            remaining=9,
            retry_after=0,
        )
    )

    global_mock = Mock(
        return_value=rl.RateLimitResult(
            allowed=True,
            limit=60,
            remaining=59,
            retry_after=0,
        )
    )

    monkeypatch.setattr(
        rl,
        "check_chat_rate_limit",
        user_mock,
    )

    monkeypatch.setattr(
        rl,
        "check_global_rate_limit",
        global_mock,
    )

    return user_mock, global_mock


# ==========================================
# 二、滑动窗口基础测试
# ==========================================

# 1. 请求允许通过
def test_request_allowed(redis_mock):

    redis_mock.eval.return_value = [1, 9, 0]

    limiter = rl.SlidingWindowRateLimiter()

    result = limiter.check(
        "test:rate_limit",
        limit=10,
        window_seconds=60,
    )

    assert result.allowed is True
    assert result.limit == 10
    assert result.remaining == 9
    assert result.retry_after == 0

    redis_mock.eval.assert_called_once()


# 2. 超过限流阈值
def test_request_rejected(redis_mock):

    redis_mock.eval.return_value = [0, 0, 15]

    limiter = rl.SlidingWindowRateLimiter()

    result = limiter.check(
        "test:rate_limit",
        limit=10,
        window_seconds=60,
    )

    assert result.allowed is False
    assert result.limit == 10
    assert result.remaining == 0
    assert result.retry_after == 15


# 3. Lua 参数传递正确
def test_lua_arguments(redis_mock):

    redis_mock.eval.return_value = [1, 9, 0]

    limiter = rl.SlidingWindowRateLimiter()

    limiter.check(
        "test:rate_limit",
        limit=10,
        window_seconds=60,
    )

    args = redis_mock.eval.call_args.args

    # Lua 脚本
    assert args[0] == rl.SLIDING_WINDOW_SCRIPT

    # Redis Key 数量
    assert args[1] == 1

    # Redis Key
    assert args[2] == "test:rate_limit"

    # 最大请求数量
    assert args[3] == 10

    # 秒转换为毫秒
    assert args[4] == 60000

    # 请求唯一标识 UUID
    assert len(args[5]) == 32


# 4. 每次请求使用不同的 UUID
def test_unique_request_id(redis_mock):

    redis_mock.eval.return_value = [1, 9, 0]

    limiter = rl.SlidingWindowRateLimiter()

    for _ in range(2):

        limiter.check(
            "test:rate_limit",
            limit=10,
            window_seconds=60,
        )

    first_id = (
        redis_mock.eval.call_args_list[0].args[5]
    )

    second_id = (
        redis_mock.eval.call_args_list[1].args[5]
    )

    assert first_id != second_id


# ==========================================
# 三、Redis 故障保护
# ==========================================

# 5. Redis 故障时禁止放行请求
def test_redis_failure(redis_mock):

    redis_mock.eval.side_effect = ConnectionError(
        "Redis unavailable"
    )

    limiter = rl.SlidingWindowRateLimiter()

    with pytest.raises(
        rl.RateLimiterUnavailableError
    ):

        limiter.check(
            "test:rate_limit",
            limit=10,
            window_seconds=60,
        )

    redis_mock.eval.assert_called_once()


# ==========================================
# 四、用户级限流
# ==========================================

# 6. 用户级限流入口
def test_chat_rate_limit(monkeypatch):

    monkeypatch.setattr(
        rl.settings,
        "rate_limit_enabled",
        True,
    )

    check_mock = Mock(
        return_value=rl.RateLimitResult(
            allowed=True,
            limit=10,
            remaining=9,
            retry_after=0,
        )
    )

    monkeypatch.setattr(
        rl.rate_limiter,
        "check",
        check_mock,
    )

    result = rl.check_chat_rate_limit(10086)

    assert result.allowed is True

    check_mock.assert_called_once_with(
        rl.build_cache_key(
            "rate_limit",
            "chat",
            10086,
        ),
        limit=(
            rl.settings
            .rate_limit_chat_max_requests
        ),
        window_seconds=(
            rl.settings
            .rate_limit_chat_window_seconds
        ),
    )


# 7. 不同用户使用不同的限流 Key
def test_user_rate_limit_isolation(
    monkeypatch,
):

    monkeypatch.setattr(
        rl.settings,
        "rate_limit_enabled",
        True,
    )

    check_mock = Mock()

    monkeypatch.setattr(
        rl.rate_limiter,
        "check",
        check_mock,
    )

    rl.check_chat_rate_limit(10086)

    rl.check_chat_rate_limit(10087)

    first_key = (
        check_mock.call_args_list[0].args[0]
    )

    second_key = (
        check_mock.call_args_list[1].args[0]
    )

    assert first_key != second_key

    assert first_key.endswith(":10086")

    assert second_key.endswith(":10087")


# 8. 关闭用户级限流
def test_rate_limit_disabled(
    redis_mock,
    monkeypatch,
):

    monkeypatch.setattr(
        rl.settings,
        "rate_limit_enabled",
        False,
    )

    result = rl.check_chat_rate_limit(10086)

    assert result.allowed is True

    assert result.retry_after == 0

    # 关闭限流后不访问 Redis
    redis_mock.eval.assert_not_called()


# ==========================================
# 五、全局限流
# ==========================================

# 9. 全局限流入口
def test_global_rate_limit(monkeypatch):

    monkeypatch.setattr(
        rl.settings,
        "rate_limit_enabled",
        True,
    )

    check_mock = Mock(
        return_value=rl.RateLimitResult(
            allowed=True,
            limit=60,
            remaining=59,
            retry_after=0,
        )
    )

    monkeypatch.setattr(
        rl.rate_limiter,
        "check",
        check_mock,
    )

    result = rl.check_global_rate_limit()

    assert result.allowed is True

    check_mock.assert_called_once_with(
        rl.build_cache_key(
            "rate_limit",
            "chat",
            "global",
        ),
        limit=(
            rl.settings
            .rate_limit_global_max_requests
        ),
        window_seconds=(
            rl.settings
            .rate_limit_global_window_seconds
        ),
    )


# 10. 全局限流关闭
def test_global_limit_disabled(
    redis_mock,
    monkeypatch,
):

    monkeypatch.setattr(
        rl.settings,
        "rate_limit_enabled",
        False,
    )

    result = rl.check_global_rate_limit()

    assert result.allowed is True

    assert result.retry_after == 0

    redis_mock.eval.assert_not_called()


# ==========================================
# 六、多层限流
# ==========================================

# 11. 用户级与全局限流全部通过
def test_layered_limit_allowed(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    result = rl.enforce_chat_rate_limit(
        10086
    )

    assert result is None

    user_mock.assert_called_once_with(
        10086
    )

    global_mock.assert_called_once_with()


# 12. 验证限流执行顺序
def test_layered_limit_order(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    operations = []

    def check_user(user_id):

        operations.append("user")

        return user_mock.return_value

    def check_global():

        operations.append("global")

        return global_mock.return_value

    user_mock.side_effect = check_user

    global_mock.side_effect = check_global

    rl.enforce_chat_rate_limit(10086)

    assert operations == [
        "user",
        "global",
    ]


# 13. 用户级限流拒绝
def test_user_limit_rejected(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    user_mock.return_value = (
        rl.RateLimitResult(
            allowed=False,
            limit=10,
            remaining=0,
            retry_after=20,
        )
    )

    with pytest.raises(
        rl.RateLimitExceededError
    ) as exc:

        rl.enforce_chat_rate_limit(
            10086
        )

    assert exc.value.scope == "user"

    assert exc.value.result.limit == 10

    assert exc.value.result.retry_after == 20

    # 用户已经超额，不再消耗全局额度
    global_mock.assert_not_called()


# 14. 全局限流拒绝
def test_global_limit_rejected(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    global_mock.return_value = (
        rl.RateLimitResult(
            allowed=False,
            limit=60,
            remaining=0,
            retry_after=30,
        )
    )

    with pytest.raises(
        rl.RateLimitExceededError
    ) as exc:

        rl.enforce_chat_rate_limit(
            10086
        )

    assert exc.value.scope == "global"

    assert exc.value.result.limit == 60

    assert exc.value.result.retry_after == 30

    user_mock.assert_called_once()

    global_mock.assert_called_once()


# 15. 用户级限流服务不可用
def test_user_limit_unavailable(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    user_mock.side_effect = (
        rl.RateLimiterUnavailableError(
            "Redis unavailable"
        )
    )

    with pytest.raises(
        rl.RateLimiterUnavailableError
    ):

        rl.enforce_chat_rate_limit(
            10086
        )

    global_mock.assert_not_called()


# 16. 全局限流服务不可用
def test_global_limit_unavailable(
    layered_limit_mocks,
):

    user_mock, global_mock = (
        layered_limit_mocks
    )

    global_mock.side_effect = (
        rl.RateLimiterUnavailableError(
            "Redis unavailable"
        )
    )

    with pytest.raises(
        rl.RateLimiterUnavailableError
    ):

        rl.enforce_chat_rate_limit(
            10086
        )

    user_mock.assert_called_once()

    global_mock.assert_called_once()


# ==========================================
# 七、FastAPI 接口测试
# ==========================================

@pytest.fixture
def api_mocks(monkeypatch):
    """
    模拟 Chat API 使用的限流服务和 Runtime。

    避免测试真正调用 Redis 或大模型。
    """

    from app import main
    from app.api import chat as chat_module

    rate_limit_mock = Mock(
        return_value=rl.RateLimitResult(
            allowed=True,
            limit=60,
            remaining=59,
            retry_after=0,
        )
    )

    runtime_mock = Mock()

    monkeypatch.setattr(
        chat_module,
        "check_global_rate_limit",
        rate_limit_mock,
    )

    monkeypatch.setattr(
        chat_module,
        "run_request",
        runtime_mock,
    )

    return (
        main.app,
        rate_limit_mock,
        runtime_mock,
    )


# 17. FastAPI 限流返回 HTTP 429
def test_api_rate_limit_response(
    api_mocks,
):

    app, rate_limit_mock, runtime_mock = (
        api_mocks
    )

    rate_limit_mock.return_value = (
        rl.RateLimitResult(
            allowed=False,
            limit=60,
            remaining=0,
            retry_after=15,
        )
    )

    client = TestClient(app)

    try:

        response = client.post(
            "/api/v1/agent/chat",
            json={
                "message": "你好",
                "thread_id": None,
            },
        )

        assert response.status_code == 429

        assert (
            response.headers["Retry-After"]
            == "15"
        )

        body = response.json()

        assert body["code"] == (
            "RATE_LIMIT_EXCEEDED"
        )

        assert body["scope"] == "global"

        assert body["limit"] == 60

        assert body["remaining"] == 0

        assert body["retry_after"] == 15

        rate_limit_mock.assert_called_once()

        # 关键：限流拒绝后禁止调用 Runtime
        runtime_mock.assert_not_called()

    finally:

        client.close()


# 18. Redis 限流服务故障返回 HTTP 503
def test_api_rate_limiter_unavailable(
    api_mocks,
):

    app, rate_limit_mock, runtime_mock = (
        api_mocks
    )

    rate_limit_mock.side_effect = (
        rl.RateLimiterUnavailableError(
            "Redis unavailable"
        )
    )

    client = TestClient(app)

    try:

        response = client.post(
            "/api/v1/agent/chat",
            json={
                "message": "你好",
                "thread_id": None,
            },
        )

        assert response.status_code == 503

        assert response.json()["code"] == (
            "RATE_LIMITER_UNAVAILABLE"
        )

        rate_limit_mock.assert_called_once()

        # Redis 故障时禁止调用 Runtime
        runtime_mock.assert_not_called()

    finally:

        client.close()


# 19. 限流通过后正常调用 Runtime
def test_api_rate_limit_allowed(
    api_mocks,
):

    app, rate_limit_mock, runtime_mock = (
        api_mocks
    )

    # 模拟 Runtime 执行成功
    runtime_mock.return_value = Mock(
        status="READY",
        thread_id="test-thread",
        route=None,
        data="你好",
        messages=[],
        memory_candidates=[],
        adjustment_target=None,
    )

    client = TestClient(app)

    try:

        response = client.post(
            "/api/v1/agent/chat",
            json={
                "message": "你好",
                "thread_id": None,
            },
        )

        assert response.status_code == 200

        body = response.json()

        assert body["status"] == "READY"

        assert body["data"] == "你好"

        assert body["thread_id"] == (
            "test-thread"
        )

        rate_limit_mock.assert_called_once()

        runtime_mock.assert_called_once_with(
            "你好",
            thread_id=None,
        )

    finally:

        client.close()
