from uuid import UUID
from unittest.mock import Mock

import pytest

from langchain.agents import create_agent

from langgraph.checkpoint.memory import (
    InMemorySaver,
)

from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

from app import runtime
from app.middleware import safety_middleware as safety
from app.guardrails.llm_guard import GuardResult

from app.memory.checkpointer import (
    create_thread_id,
    build_thread_config,
)

from app.schemas.intent import (
    IntentResult,
    IntentType,
    IntentSource,
)

from app.schemas.route import RouteTarget


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setattr(safety, "guarded_call", Mock(return_value=GuardResult(
        decision="PASS", safety="Safe", categories=[],
    )))

    # 每个测试使用独立 Checkpointer
    # 防止不同测试之间发生状态污染
    return create_agent(

        model=FakeListChatModel(
            responses=[
                "模拟健康咨询回复"
            ]
        ),

        tools=[],
        middleware=[safety.SafetyMiddleware()],

        checkpointer=InMemorySaver(),
    )


@pytest.fixture(autouse=True)
def mock_memory(monkeypatch):
    """隔离独立的健康记忆提取模型。"""

    monkeypatch.setattr(
        runtime,
        "extract_memory_candidates",
        Mock(return_value=([], [])),
    )


# ==========================================
# 1. 会话 ID 创建测试（1条）
# ==========================================

def test_create_thread_id():

    first = create_thread_id()

    second = create_thread_id()

    # 确认生成的是有效 UUID
    assert UUID(first)

    assert UUID(second)

    # 不同会话 ID 不应相同
    assert first != second


# ==========================================
# 2. 会话配置测试（1条）
# ==========================================

def test_build_thread_config():

    config = build_thread_config(
        "thread-001"
    )

    assert config == {

        "configurable": {

            "thread_id": "thread-001",

        }

    }


# ==========================================
# 3. 无效会话 ID 测试（4条）
# ==========================================

@pytest.mark.parametrize(
    "thread_id",
    [
        "",
        "   ",
        "x" * 129,
        10086,
    ],
)
def test_invalid_thread_id(thread_id):

    with pytest.raises(ValueError):

        build_thread_config(
            thread_id
        )


# ==========================================
# 4. 自动创建会话测试（1条）
# ==========================================

def test_runtime_creates_thread(agent):

    result = runtime.run_health_chat(
        "最近总是睡不好",
        agent=agent,
    )

    assert result.status == "READY"

    assert result.thread_id

    # 验证返回的是有效 UUID
    assert UUID(result.thread_id)

    # 获取真实 Checkpoint
    state = agent.get_state(
        build_thread_config(
            result.thread_id
        )
    )

    assert len(
        state.values["messages"]
    ) == 2

    print(
        f"\n新建会话：{result.thread_id}"
    )


# ==========================================
# 5. 同一会话连续对话（1条）
# ==========================================

def test_runtime_same_thread(agent):

    first = runtime.run_health_chat(
        "我最近睡眠不好",
        agent=agent,
    )

    second = runtime.run_health_chat(
        "我每天凌晨才睡觉",
        agent=agent,
        thread_id=first.thread_id,
    )

    assert first.status == "READY"

    assert second.status == "READY"

    # 两次请求属于同一会话
    assert (
        first.thread_id
        == second.thread_id
    )

    state = agent.get_state(
        build_thread_config(
            second.thread_id
        )
    )

    messages = state.values[
        "messages"
    ]

    # 两轮对话，共四条消息
    assert len(messages) == 4

    assert messages[0].content == (
        "我最近睡眠不好"
    )

    assert messages[2].content == (
        "我每天凌晨才睡觉"
    )

    print("\n同一会话历史：")

    for message in messages:

        print(
            f"{message.type}: "
            f"{message.content}"
        )


# ==========================================
# 6. Runtime 会话隔离测试（1条）
# ==========================================

def test_runtime_thread_isolation(agent):

    first = runtime.run_health_chat(
        "会话A：睡眠咨询",
        agent=agent,
    )

    second = runtime.run_health_chat(
        "会话B：饮食咨询",
        agent=agent,
    )

    assert first.status == "READY"

    assert second.status == "READY"

    assert (
        first.thread_id
        != second.thread_id
    )

    first_state = agent.get_state(
        build_thread_config(
            first.thread_id
        )
    )

    second_state = agent.get_state(
        build_thread_config(
            second.thread_id
        )
    )

    first_messages = (
        first_state.values["messages"]
    )

    second_messages = (
        second_state.values["messages"]
    )

    # 两个独立会话分别拥有两条消息
    assert len(first_messages) == 2

    assert len(second_messages) == 2

    assert first_messages[0].content == (
        "会话A：睡眠咨询"
    )

    assert second_messages[0].content == (
        "会话B：饮食咨询"
    )

    print("\nRuntime 会话隔离成功")


# ==========================================
# 7. 指定会话 ID 测试（1条）
# ==========================================

def test_runtime_explicit_thread(agent):

    result = runtime.run_health_chat(
        "健康咨询",
        agent=agent,
        thread_id="thread-10086",
    )

    assert result.status == "READY"

    assert result.thread_id == (
        "thread-10086"
    )


# ==========================================
# 8. 无效会话禁止执行 Agent（1条）
# ==========================================

def test_invalid_thread_blocks_agent():

    mock_agent = Mock()

    result = runtime.run_health_chat(
        "健康咨询",
        agent=mock_agent,
        thread_id="",
    )

    assert result.status == "REVIEW"

    assert result.data is None

    # 无效会话不能进入 Agent
    mock_agent.invoke.assert_not_called()


# ==========================================
# 9. 统一入口传递会话标识（1条）
# ==========================================

def test_run_request_passes_thread_id(
    monkeypatch,
):

    # 模拟入口安全审查
    monkeypatch.setattr(
        runtime,
        "require_input_pass",
        Mock(return_value=None),
    )

    # 模拟意图识别
    monkeypatch.setattr(
        runtime,
        "resolve_intent",
        Mock(
            return_value=IntentResult(

                intent=IntentType.HEALTH_CHAT,

                source=IntentSource.SMALL_LLM,
            )
        ),
    )

    # 模拟健康咨询执行
    mock_health = Mock(

        return_value=runtime.RuntimeResult(

            status="READY",

            data="模拟回复",

            thread_id="thread-001",
        )
    )

    monkeypatch.setattr(
        runtime,
        "run_health_chat",
        mock_health,
    )

    result = runtime.run_request(
        "最近睡眠不好",
        thread_id="thread-001",
    )

    assert result.status == "READY"

    assert result.thread_id == (
        "thread-001"
    )

    assert result.route.target == (
        RouteTarget.HEALTH_AGENT
    )

    # 验证 Runtime 正确传递会话标识
    mock_health.assert_called_once_with(

        "最近睡眠不好",

        agent=None,

        thread_id="thread-001",
        registry=runtime.safe_checkpoint_registry,
        environment_context=None,
        pending_repository=None,
        user_id=None,
    )
