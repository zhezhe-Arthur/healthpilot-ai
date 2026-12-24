from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from app.infrastructure import rate_limiter as rl
from tests.shared.redis_fixtures import redis_case, redis_lifecycle
from tests.shared.api_fixtures import authenticated_test_app, owned_thread_stub, lifespan_resources, public_key_lifecycle, TEST_THREAD
pytestmark = pytest.mark.usefixtures("owned_thread_stub")


@pytest.mark.redis
def test_real_api_quota_consumed_once_and_rejections_stop_runtime(redis_case, redis_lifecycle, monkeypatch):
    from app import main
    from app.api import chat
    from app.runtime import RuntimeResult
    monkeypatch.setattr(rl.settings, "rate_limit_global_max_requests", 2)
    execute = Mock(return_value=RuntimeResult(status="READY", data="模拟回复", thread_id=TEST_THREAD))
    monkeypatch.setattr(chat, "run_request", execute)
    with TestClient(authenticated_test_app()) as client:
        for _ in range(2):
            assert client.post("/api/v1/agent/chat", json={"message": "测试"}).status_code == 200
        key = rl.build_cache_key("rate_limit", "chat", "global")
        assert redis_case.client.zcard(key) == 2
        denied = client.post("/api/v1/agent/chat", json={"message": "测试"})
        assert denied.status_code == 429
        assert int(denied.headers["Retry-After"]) == denied.json()["retry_after"]
        assert redis_case.client.zcard(key) == 2
        assert execute.call_count == 2
        assert client.get("/health").status_code == 200
        assert redis_case.client.zcard(key) == 2


@pytest.mark.redis
def test_connection_refused_api_fails_closed(redis_case, redis_lifecycle, monkeypatch):
    import socket
    from redis import Redis
    from redis.retry import Retry
    from redis.backoff import NoBackoff
    from app import main
    from app.api import chat
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    client = Redis(host="127.0.0.1", port=port, socket_connect_timeout=0.1,
                   socket_timeout=0.1, retry=Retry(NoBackoff(), 0))
    execute = Mock()
    monkeypatch.setattr(rl, "get_redis_client", lambda: client)
    monkeypatch.setattr(chat, "run_request", execute)
    try:
        with TestClient(authenticated_test_app()) as app_client:
            response = app_client.post("/api/v1/agent/chat", json={"message": "测试"})
            assert response.status_code == 503
            assert response.json()["code"] == "RATE_LIMITER_UNAVAILABLE"
            assert "Retry-After" not in response.headers
            assert app_client.get("/health").status_code == 200
        execute.assert_not_called()
    finally:
        client.close()


def test_untrusted_user_id_cannot_enable_personal_limit(api_mocks, redis_lifecycle):
    app, check, execute = api_mocks
    with TestClient(app) as client:
        response = client.post("/api/v1/agent/chat", json={"message": "测试", "user_id": 123})
    assert response.status_code == 422
    execute.assert_not_called()
    assert check.call_count == 1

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

    monkeypatch.setattr(rl, "check_chat_rate_limit", Mock(return_value=rl.RateLimitResult(True, 10, 9, 0)))
    runtime_mock = Mock()

    monkeypatch.setattr(
        rl,
        "check_global_rate_limit",
        rate_limit_mock,
    )

    monkeypatch.setattr(
        chat_module,
        "run_request",
        runtime_mock,
    )

    return (
        authenticated_test_app(),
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
        thread_id=TEST_THREAD,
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
            TEST_THREAD
        )

        rate_limit_mock.assert_called_once()

        runtime_mock.assert_called_once_with(
            "你好",
            thread_id=TEST_THREAD,
            health_agent=app.state.health_agent,
            registry=app.state.safe_checkpoint_registry,
            business_context=None,
        )

    finally:

        client.close()
