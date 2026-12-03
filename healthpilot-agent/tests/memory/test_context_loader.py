from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from langchain.agents import create_agent

from langgraph.checkpoint.memory import (
    InMemorySaver,
)

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
    SystemMessage,
    ToolMessage,
)

from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

from app.memory.context_loader import (
    extract_recent_messages,
    load_conversation_context,
)


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def agent():
    """创建具有真实 Checkpointer 的测试 Agent。"""

    return create_agent(
        model=FakeListChatModel(
            responses=["模拟健康咨询回复"]
        ),
        tools=[],
        checkpointer=InMemorySaver(),
    )


def invoke_agent(agent, thread_id, text):
    """向指定会话添加一轮对话。"""

    return agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": text,
                }
            ]
        },
        config={
            "configurable": {
                "thread_id": thread_id,
            }
        },
    )


# ==========================================
# 1. 普通消息提取测试
# ==========================================

def test_extract_normal_messages():

    raw_messages = [
        HumanMessage(
            content="我最近睡不好"
        ),
        AIMessage(
            content="建议规律作息"
        ),
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages
        )
    )

    assert len(messages) == 2

    assert messages[0].role == "user"

    assert messages[0].content == (
        "我最近睡不好"
    )

    assert messages[1].role == "assistant"

    assert messages[1].content == (
        "建议规律作息"
    )

    assert truncated is False


# ==========================================
# 2. 过滤系统及工具消息
# ==========================================

def test_filter_system_and_tool_messages():

    raw_messages = [

        SystemMessage(
            content="系统提示词"
        ),

        HumanMessage(
            content="查询我的健康信息"
        ),

        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "query_profile",
                    "args": {},
                    "id": "call-001",
                }
            ],
        ),

        ToolMessage(
            content="模拟健康资料",
            tool_call_id="call-001",
        ),

        AIMessage(
            content="查询完成"
        ),
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages
        )
    )

    assert len(messages) == 2

    assert messages[0].content == (
        "查询我的健康信息"
    )

    assert messages[1].content == (
        "查询完成"
    )

    # 过滤不支持的消息不属于长度截断
    assert truncated is False


# ==========================================
# 3. 过滤空消息
# ==========================================

def test_filter_empty_messages():

    messages, _ = extract_recent_messages(
        [
            HumanMessage(content=""),
            AIMessage(content="   "),
            HumanMessage(content="健康咨询"),
        ]
    )

    assert len(messages) == 1

    assert messages[0].content == (
        "健康咨询"
    )


# ==========================================
# 4. 过滤非文本消息
# ==========================================

def test_filter_non_text_messages():

    raw_messages = [
        HumanMessage(
            content=[
                {
                    "type": "text",
                    "text": "内容块格式",
                }
            ]
        )
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages
        )
    )

    assert messages == []

    assert truncated is False


# ==========================================
# 5. 最近消息数量限制
# ==========================================

def test_max_messages():

    raw_messages = [
        HumanMessage(
            content=f"消息{i}"
        )
        for i in range(10)
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages,
            max_messages=3,
        )
    )

    assert len(messages) == 3

    assert [
        message.content
        for message in messages
    ] == [
        "消息7",
        "消息8",
        "消息9",
    ]

    assert truncated is True


# ==========================================
# 6. 单条消息长度限制
# ==========================================

def test_max_message_chars():

    raw_messages = [
        HumanMessage(
            content="健康" * 100
        )
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages,
            max_message_chars=20,
        )
    )

    assert len(messages) == 1

    assert len(
        messages[0].content
    ) == 20

    assert truncated is True


# ==========================================
# 7. 总字符数限制
# ==========================================

def test_max_total_chars():

    raw_messages = [
        HumanMessage(
            content="A" * 50
        ),
        AIMessage(
            content="B" * 50
        ),
        HumanMessage(
            content="C" * 50
        ),
    ]

    messages, truncated = (
        extract_recent_messages(
            raw_messages,
            max_total_chars=80,
        )
    )

    total_chars = sum(
        len(message.content)
        for message in messages
    )

    assert total_chars == 80

    assert len(messages) == 2

    # 优先保留最新消息
    assert messages[-1].content == (
        "C" * 50
    )

    assert messages[0].content == (
        "B" * 30
    )

    assert truncated is True


# ==========================================
# 8. 无效限制参数测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_messages": 0},
        {"max_message_chars": -1},
        {"max_total_chars": 0},
    ],
)
def test_invalid_limits(kwargs):

    with pytest.raises(ValueError):

        extract_recent_messages(
            [],
            **kwargs,
        )


# ==========================================
# 9. 新会话无历史记录
# ==========================================

def test_new_conversation():

    mock_agent = Mock()

    context = load_conversation_context(
        None,
        agent=mock_agent,
    )

    assert context.loaded is True

    assert context.messages == []

    assert context.thread_id is None

    # 新会话不需要读取 Checkpointer
    mock_agent.get_state.assert_not_called()


# ==========================================
# 10. 读取真实 Checkpointer
# ==========================================

def test_load_real_context(agent):

    thread_id = "thread-001"

    invoke_agent(
        agent,
        thread_id,
        "我最近睡不好",
    )

    invoke_agent(
        agent,
        thread_id,
        "我每天凌晨才睡觉",
    )

    context = load_conversation_context(
        thread_id,
        agent=agent,
    )

    assert context.loaded is True

    assert context.thread_id == thread_id

    assert len(context.messages) == 4

    assert context.messages[0].content == (
        "我最近睡不好"
    )

    assert context.messages[2].content == (
        "我每天凌晨才睡觉"
    )

    print(
        "\n历史上下文：",
        context.model_dump_json(
            indent=2
        ),
    )


# ==========================================
# 11. 不同会话历史隔离
# ==========================================

def test_context_thread_isolation(agent):

    invoke_agent(
        agent,
        "thread-A",
        "会话A：睡眠咨询",
    )

    invoke_agent(
        agent,
        "thread-B",
        "会话B：饮食咨询",
    )

    context_a = load_conversation_context(
        "thread-A",
        agent=agent,
    )

    context_b = load_conversation_context(
        "thread-B",
        agent=agent,
    )

    assert context_a.loaded is True

    assert context_b.loaded is True

    assert len(context_a.messages) == 2

    assert len(context_b.messages) == 2

    assert context_a.messages[0].content == (
        "会话A：睡眠咨询"
    )

    assert context_b.messages[0].content == (
        "会话B：饮食咨询"
    )


# ==========================================
# 12. 未保存状态的会话
# ==========================================

def test_unknown_thread(agent):

    context = load_conversation_context(
        "not-existing-thread",
        agent=agent,
    )

    assert context.loaded is True

    assert context.messages == []

    assert context.error is None


# ==========================================
# 13. 无效会话标识
# ==========================================

def test_invalid_thread_id():

    mock_agent = Mock()

    context = load_conversation_context(
        "",
        agent=mock_agent,
    )

    assert context.loaded is False

    assert context.messages == []

    assert context.error

    mock_agent.get_state.assert_not_called()


# ==========================================
# 14. Checkpointer 读取失败
# ==========================================

def test_context_load_failure():

    mock_agent = Mock()

    mock_agent.get_state.side_effect = (
        RuntimeError(
            "模拟状态读取失败"
        )
    )

    context = load_conversation_context(
        "thread-001",
        agent=mock_agent,
    )

    assert context.loaded is False

    assert context.messages == []

    assert context.error == (
        "历史上下文读取失败"
    )


# ==========================================
# 15. 读取历史不执行 Agent
# ==========================================

def test_read_context_without_invoke():

    mock_agent = Mock()

    mock_agent.get_state.return_value = (
        SimpleNamespace(
            values={
                "messages": [
                    HumanMessage(
                        content="睡眠咨询"
                    )
                ]
            }
        )
    )

    context = load_conversation_context(
        "thread-001",
        agent=mock_agent,
    )

    assert context.loaded is True

    assert len(context.messages) == 1

    # 验证只读取了一次状态
    mock_agent.get_state.assert_called_once_with(
        {
            "configurable": {
                "thread_id": "thread-001"
            }
        }
    )

    # 没有执行 Agent
    mock_agent.invoke.assert_not_called()

    # 没有修改 Agent 状态
    mock_agent.update_state.assert_not_called()


# ==========================================
# 16. 读取过程不修改原始消息
# ==========================================

def test_original_messages_not_modified():

    original = HumanMessage(
        content="A" * 100
    )

    messages, truncated = (
        extract_recent_messages(
            [original],
            max_message_chars=20,
        )
    )

    assert len(
        original.content
    ) == 100

    assert len(
        messages[0].content
    ) == 20

    assert truncated is True


# ==========================================
# 17. 结构化结果序列化
# ==========================================

def test_context_serialization():

    mock_agent = Mock()

    mock_agent.get_state.return_value = (
        SimpleNamespace(
            values={
                "messages": [
                    HumanMessage(
                        content="睡眠咨询"
                    ),
                    AIMessage(
                        content="建议规律作息"
                    ),
                ]
            }
        )
    )

    context = load_conversation_context(
        "thread-001",
        agent=mock_agent,
    )

    data = context.model_dump(
        mode="json"
    )

    assert data["thread_id"] == (
        "thread-001"
    )

    assert data["loaded"] is True

    assert data["messages"] == [
        {
            "role": "user",
            "content": "睡眠咨询",
        },
        {
            "role": "assistant",
            "content": "建议规律作息",
        },
    ]