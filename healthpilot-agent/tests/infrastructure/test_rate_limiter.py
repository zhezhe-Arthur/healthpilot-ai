
from unittest.mock import Mock

import pytest

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.infrastructure import rate_limiter as rl
from tests.shared.redis_fixtures import redis_case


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


@pytest.mark.parametrize("raw", [None, [], [2, 0, 0], ["0", 0, 1], [True, 0, 0],
    [1, -1, 0], [1, 10, 0], [1, 0, 5], [0, 1, 1], [0, 0, 0], [0, 0, 61]])
def test_invalid_lua_reply_is_unavailable_not_allowed(redis_mock, raw):
    redis_mock.eval.return_value = raw
    with pytest.raises(rl.RateLimiterUnavailableError):
        rl.SlidingWindowRateLimiter().check("test", limit=10, window_seconds=60)


@pytest.mark.redis
def test_real_atomic_100_threads(redis_case):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    barrier = Barrier(100, timeout=5)
    key = redis_case.key("atomic")

    def request(_):
        barrier.wait()
        return rl.rate_limiter.check(key, limit=17, window_seconds=10)

    with ThreadPoolExecutor(max_workers=100) as pool:
        results = list(pool.map(request, range(100)))
    assert sum(r.allowed for r in results) == 17
    assert redis_case.client.zcard(key) == 17
    assert all(r.remaining == 0 and 1 <= r.retry_after <= 10 for r in results if not r.allowed)
    assert 0 < redis_case.client.pttl(key) <= 10000


@pytest.mark.redis
def test_real_user_isolation_and_shared_global_limit(redis_case, monkeypatch):
    monkeypatch.setattr(rl.settings, "rate_limit_chat_max_requests", 2)
    monkeypatch.setattr(rl.settings, "rate_limit_global_max_requests", 3)
    assert rl.check_chat_rate_limit(101).allowed
    assert rl.check_chat_rate_limit(101).allowed
    assert not rl.check_chat_rate_limit(101).allowed
    assert rl.check_chat_rate_limit(102).allowed
    for _ in range(3):
        assert rl.check_global_rate_limit().allowed
    assert not rl.check_global_rate_limit().allowed
    assert redis_case.client.zcard(rl.build_cache_key("rate_limit", "chat", "global")) == 3


def fixed_clock_script():
    # 仅测试时把 TIME 替换成固定 Redis 时间；生产 Lua 正文保持原样。
    return """
local real_call = redis.call
local redis = {call = function(command, ...)
    if command == 'TIME' then return {'1000', '0'} end
    return real_call(command, ...)
end}
""" + rl.SLIDING_WINDOW_SCRIPT


@pytest.mark.redis
def test_real_same_millisecond_requests_are_not_overwritten(redis_case):
    key = redis_case.key("same-ms")
    for index in range(25):
        result = redis_case.client.eval(fixed_clock_script(), 1, key, 25, 10000, str(index))
        assert result == [1, 24 - index, 0]
    assert redis_case.client.zcard(key) == 25
    assert redis_case.client.eval(fixed_clock_script(), 1, key, 25, 10000, "rejected") == [0, 0, 10]


@pytest.mark.redis
def test_real_lower_limit_retry_after_uses_required_expiration(redis_case):
    key = redis_case.key("lower")
    for index in range(5):
        assert redis_case.client.eval(fixed_clock_script(), 1, key, 5, 10000, str(index))[0] == 1
    # 相对固定 now=1000000ms，五条记录分别还需1、3、5、7、9秒过期。
    redis_case.client.zadd(key, {str(i): 991000 + i * 2000 for i in range(5)})
    assert redis_case.client.eval(fixed_clock_script(), 1, key, 2, 10000, "new") == [0, 0, 7]
    assert redis_case.client.zcard(key) == 5


@pytest.mark.redis
def test_real_window_excludes_exact_cutoff_and_rounds_retry_up(redis_case):
    key = redis_case.key("boundary")
    pipe = redis_case.client.pipeline()
    pipe.zadd(key, {"outside": 989999, "exact": 990000, "inside": 990001})
    pipe.pexpire(key, 10000)
    pipe.execute()
    assert redis_case.client.eval(fixed_clock_script(), 1, key, 1, 10000, "new") == [0, 0, 1]
    assert redis_case.client.zrange(key, 0, -1) == ["inside"]
    redis_case.client.zadd(key, {"inside": 991001})
    assert redis_case.client.eval(fixed_clock_script(), 1, key, 1, 10000, "new") == [0, 0, 2]


@pytest.mark.redis
def test_real_key_expires(redis_case):
    import time
    from threading import Event
    key = redis_case.key("expiry")
    assert rl.rate_limiter.check(key, limit=1, window_seconds=1).allowed
    assert 0 < redis_case.client.pttl(key) <= 1000
    deadline = time.monotonic() + 3
    while redis_case.client.exists(key) and time.monotonic() < deadline:
        Event().wait(0.02)
    assert not redis_case.client.exists(key)


@pytest.mark.redis
def test_real_wrong_type_fails_closed(redis_case):
    key = redis_case.key("wrongtype")
    redis_case.client.set(key, "not-a-zset", ex=10)
    with pytest.raises(rl.RateLimiterUnavailableError):
        rl.rate_limiter.check(key, limit=1, window_seconds=10)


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
