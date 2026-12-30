
from unittest.mock import Mock

import pytest

from fastapi.testclient import TestClient

from tests.shared.api_fixtures import authenticated_test_app as create_app, owned_thread_stub, lifespan_resources, public_key_lifecycle

from app.api import chat as chat_api

from app.runtime import RuntimeResult
from app.runtime_context import BusinessRequestContext
from app.infrastructure.service_auth import AuthenticatedContext

from app.intent.router import route_intent

from app.schemas.intent import (
    IntentResult,
    IntentType,
    IntentSource,
)


# ==========================================
# 公共测试客户端
# ==========================================

@pytest.fixture
def client():

    with TestClient(create_app()) as client:

        yield client


# ==========================================
# 公共接口地址
# ==========================================

CHAT_URL = "/api/v1/agent/chat"


# ==========================================
# 1. 正常对话请求
# ==========================================

def test_chat_success(client, monkeypatch):

    # 构造模拟 Runtime 执行结果
    route = route_intent(
        IntentResult(
            intent=IntentType.OUT_OF_SCOPE,
            source=IntentSource.SMALL_LLM,
        )
    )

    mock_runtime = Mock(
        return_value=RuntimeResult(
            status="READY",
            data="Redis是一种内存数据存储系统。",
            thread_id="11111111-1111-4111-8111-111111111111",
            route=route,
        )
    )

    # 替换 Chat API 实际使用的 Runtime
    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    # 发送 HTTP 请求
    response = client.post(
        CHAT_URL,
        json={
            "message": "Redis是什么？",
            "thread_id": None,
        },
    )

    # 验证 HTTP 响应
    assert response.status_code == 200

    payload = response.json()

    assert payload["status"] == "READY"

    assert payload["intent"] == "OUT_OF_SCOPE"

    assert payload["thread_id"] == "11111111-1111-4111-8111-111111111111"

    assert payload["data"] == (
        "Redis是一种内存数据存储系统。"
    )

    # 验证 Runtime 的调用参数
    mock_runtime.assert_called_once_with(
        "Redis是什么？",
        thread_id="11111111-1111-4111-8111-111111111111",
        health_agent=client.app.state.health_agent,
        registry=client.app.state.safe_checkpoint_registry,
        pending_repository=client.app.state.pending_interrupt_repository,
        business_context=BusinessRequestContext(
            AuthenticatedContext("test-java", 10086, "test-jti", 0, 30),
            client.app.state.java_business_client,
            environment_service=client.app.state.environment_service,
        ),
    )

    print("\nHTTP接口响应：", payload)


# ==========================================
# 2. 已有会话请求
# ==========================================

def test_existing_thread(client, monkeypatch):

    mock_runtime = Mock(
        return_value=RuntimeResult(
            status="READY",
            data="模拟多轮对话回复",
            thread_id="11111111-1111-4111-8111-111111111111",
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "继续之前的咨询",
            "thread_id": "11111111-1111-4111-8111-111111111111",
        },
    )

    assert response.status_code == 200

    assert response.json()["thread_id"] == (
        "11111111-1111-4111-8111-111111111111"
    )

    mock_runtime.assert_called_once_with(
        "继续之前的咨询",
        thread_id="11111111-1111-4111-8111-111111111111",
        health_agent=client.app.state.health_agent,
        registry=client.app.state.safe_checkpoint_registry,
        pending_repository=client.app.state.pending_interrupt_repository,
        business_context=BusinessRequestContext(
            AuthenticatedContext("test-java", 10086, "test-jti", 0, 30),
            client.app.state.java_business_client,
            environment_service=client.app.state.environment_service,
        ),
    )


# ==========================================
# 3. 无效请求不能进入 Runtime（5条）
# ==========================================

@pytest.mark.parametrize(
    "payload",
    [
        {},

        {"message": ""},

        {"message": "   "},

        {"message": "a" * 12001},

        {
            "message": "你好",
            "skip_safety": True,
        },
    ],
)
def test_invalid_request(
    client,
    monkeypatch,
    payload,
):

    mock_runtime = Mock()

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json=payload,
    )

    # FastAPI 请求参数校验失败
    assert response.status_code == 422

    # 不允许无效请求进入 Runtime
    mock_runtime.assert_not_called()


# ==========================================
# 4. REVIEW 状态
# ==========================================

def test_review_response(client, monkeypatch):

    mock_runtime = Mock(
        return_value=RuntimeResult(
            status="REVIEW",
            messages=["请补充必要信息"],
            thread_id="11111111-1111-4111-8111-111111111111",
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "那就改成20分钟吧"
        },
    )

    # HTTP 通信成功
    assert response.status_code == 200

    # 业务层需要进一步处理
    assert response.json()["status"] == (
        "REVIEW"
    )

    assert response.json()["data"] is None

    assert response.json()["messages"] == [
        "请补充必要信息"
    ]


# ==========================================
# 5. REJECT 安全拒绝状态
# ==========================================

def test_reject_response(client, monkeypatch):

    mock_runtime = Mock(
        return_value=RuntimeResult(
                         thread_id="11111111-1111-4111-8111-111111111111",
            status="REJECT",
            messages=["当前请求无法处理"],
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "模拟被拒绝的用户输入"
        },
    )

    assert response.status_code == 200

    assert response.json()["status"] == "REJECT"

    assert response.json()["data"] is None


# ==========================================
# 6. 未预期的服务器异常
# ==========================================

def test_runtime_exception(client, monkeypatch):

    mock_runtime = Mock(
        side_effect=RuntimeError(
            "模拟内部敏感异常信息"
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "你好"
        },
    )

    assert response.status_code == 500

    assert response.json()["detail"] == (
        "Agent 服务暂时无法处理请求。"
    )

    # 禁止暴露底层异常详情
    assert "模拟内部敏感异常信息" not in (
        response.text
    )


# ==========================================
# 7. 不暴露完整内部路由
# ==========================================

def test_internal_route_not_exposed(
    client,
    monkeypatch,
):

    route = route_intent(
        IntentResult(
            intent=IntentType.HEALTH_CHAT,
            source=IntentSource.RULE,
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        Mock(
            return_value=RuntimeResult(
                             thread_id="11111111-1111-4111-8111-111111111111",
                status="READY",
                data="模拟健康咨询回复",
                route=route,
            )
        ),
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "最近睡眠不好"
        },
    )

    assert response.status_code == 200

    payload = response.json()

    # 对外只暴露必要的意图信息
    assert payload["intent"] == "HEALTH_CHAT"

    assert "route" not in payload

    assert "matched_rules" not in payload

    assert "reason" not in payload


# ==========================================
# 8. 非 READY 状态禁止返回业务数据（2条）
# ==========================================

@pytest.mark.parametrize(
    "status",
    ["REVIEW", "REJECT"],
)
def test_block_non_ready_data(
    client,
    monkeypatch,
    status,
):

    # 模拟内部模块错误地携带了候选数据
    mock_runtime = Mock(
        return_value=RuntimeResult(
                         thread_id="11111111-1111-4111-8111-111111111111",
            status=status,
            data="不应返回的内部数据",
            memory_candidates=[
                {"value": "不应返回的记忆"}
            ],
            adjustment_target={
                "planId": 10086
            },
        )
    )

    monkeypatch.setattr(
        chat_api,
        "run_request",
        mock_runtime,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "模拟业务请求"
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["status"] == status

    assert payload["data"] is None

    assert payload["memory_candidates"] == []

    assert payload["adjustment_target"] is None


# ==========================================
# 9. OpenAPI 接口注册测试
# ==========================================

@pytest.mark.parametrize("field", ["userId", "sessionId", "delegation_token", "delegationToken"])
def test_external_identity_cannot_be_submitted(client, monkeypatch, field):
    run = Mock()
    monkeypatch.setattr(chat_api, "run_request", run)
    response = client.post(CHAT_URL, json={"message": "查看我的健康画像", field: "synthetic"})
    assert response.status_code == 422
    assert "synthetic" not in response.text
    run.assert_not_called()


def test_validation_does_not_echo_private_input(client, monkeypatch):
    run = Mock()
    monkeypatch.setattr(chat_api, "run_request", run)
    response = client.post(CHAT_URL, json={"message": {"notes": "synthetic-private-note"}})
    assert response.status_code == 422
    assert "synthetic-private-note" not in response.text
    assert "input" not in response.json()["detail"][0]
    run.assert_not_called()


def test_chat_openapi(client):

    response = client.get(
        "/openapi.json"
    )

    assert response.status_code == 200

    schema = response.json()

    # 确认 Chat API 注册成功
    assert CHAT_URL in schema["paths"]

    # 确认支持 POST 请求
    assert "post" in schema["paths"][CHAT_URL]


from tests.shared.redis_fixtures import redis_lifecycle, allow_global_limit
pytestmark = pytest.mark.usefixtures("redis_lifecycle", "allow_global_limit", "owned_thread_stub")
