
import pytest

from pydantic import ValidationError

from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
)

from app.schemas.intent import IntentType


# ==========================================
# 1. 新会话请求
# ==========================================

def test_new_session_request():

    request = ChatRequest(
        message="Redis是什么？"
    )

    assert request.message == "Redis是什么？"

    assert request.thread_id is None


# ==========================================
# 2. 已有会话请求
# ==========================================

def test_existing_session_request():

    request = ChatRequest(
        message="最近睡眠不好",
        thread_id="thread-A",
    )

    assert request.thread_id == "thread-A"


# ==========================================
# 3. 去除输入首尾空白
# ==========================================

def test_strip_request_fields():

    request = ChatRequest(
        message="  Redis是什么？  ",
        thread_id="  thread-A  ",
    )

    assert request.message == "Redis是什么？"

    assert request.thread_id == "thread-A"


# ==========================================
# 4. 空消息拒绝（3条）
# ==========================================

@pytest.mark.parametrize(
    "message",
    ["", "   ", "\n"],
)
def test_empty_message(message):

    with pytest.raises(ValidationError):

        ChatRequest(
            message=message
        )


# ==========================================
# 5. 消息长度限制
# ==========================================

def test_message_too_long():

    with pytest.raises(ValidationError):

        ChatRequest(
            message="a" * 12001
        )


# ==========================================
# 6. 最大合法消息长度
# ==========================================

def test_max_message_length():

    request = ChatRequest(
        message="a" * 12000
    )

    assert len(request.message) == 12000


# ==========================================
# 7. 无效会话标识（3条）
# ==========================================

@pytest.mark.parametrize(
    "thread_id",
    ["", "   ", "a" * 129],
)
def test_invalid_thread_id(thread_id):

    with pytest.raises(ValidationError):

        ChatRequest(
            message="你好",
            thread_id=thread_id,
        )


# ==========================================
# 8. 禁止未定义请求字段
# ==========================================

def test_extra_request_field():

    with pytest.raises(ValidationError):

        ChatRequest(
            message="你好",
            skip_safety=True,
        )


# ==========================================
# 9. 正常问答响应
# ==========================================

def test_ready_response():

    response = ChatResponse(
        status="READY",
        thread_id="thread-A",
        intent=IntentType.OUT_OF_SCOPE,
        data="Redis是一种数据存储系统。",
    )

    assert response.status == "READY"

    assert response.intent == (
        IntentType.OUT_OF_SCOPE
    )

    assert response.memory_candidates == []


# ==========================================
# 10. 需要澄清的响应
# ==========================================

def test_review_response():

    response = ChatResponse(
        status="REVIEW",
        intent=IntentType.UNKNOWN,
        messages=[
            "请补充必要信息"
        ],
    )

    assert response.status == "REVIEW"

    assert response.data is None

    assert len(response.messages) == 1


# ==========================================
# 11. 安全拒绝响应
# ==========================================

def test_reject_response():

    response = ChatResponse(
        status="REJECT",
        messages=[
            "当前请求无法处理"
        ],
    )

    assert response.status == "REJECT"

    assert response.data is None


# ==========================================
# 12. 禁止无效业务状态
# ==========================================

def test_invalid_response_status():

    with pytest.raises(ValidationError):

        ChatResponse(
            status="SUCCESS"
        )


# ==========================================
# 13. 验证 JSON 序列化
# ==========================================

def test_response_serialization():

    response = ChatResponse(
        status="READY",
        thread_id="thread-A",
        intent=IntentType.HEALTH_CHAT,
        data="建议保持规律作息。",
    )

    # 将 Enum 等 Python 对象转换为 JSON 兼容类型
    payload = response.model_dump(
        mode="json"
    )

    assert payload == {
        "status": "READY",
        "thread_id": "thread-A",
        "intent": "HEALTH_CHAT",
        "data": "建议保持规律作息。",
        "messages": [],
        "memory_candidates": [],
        "adjustment_target": None,
    }

    print("\n接口响应数据：", payload)


# ==========================================
# 14. 默认列表不能相互污染
# ==========================================

def test_response_list_isolation():

    response_a = ChatResponse(
        status="READY"
    )

    response_b = ChatResponse(
        status="READY"
    )

    response_a.messages.append(
        "测试消息"
    )

    assert response_b.messages == []

    assert response_a.messages == [
        "测试消息"
    ]


# ==========================================
# 15. 保留计划调整依据
# ==========================================

def test_adjustment_target_preserved():

    target = {
        "planId": 10086,
        "version": 2,
        "status": "DRAFT",
    }

    response = ChatResponse(
        status="READY",
        intent=IntentType.ADJUST_PLAN,
        adjustment_target=target,
    )

    assert response.adjustment_target == target
