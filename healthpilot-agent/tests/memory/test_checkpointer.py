import pytest

# LangChain Agent 创建函数
from langchain.agents import create_agent

# LangGraph 内存版 Checkpointer
from langgraph.checkpoint.memory import InMemorySaver

# 模拟语言模型，不调用真实 API
from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

# 消息类型
from langchain_core.messages import (
    HumanMessage,
    AIMessage,
)


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def agent():
    """创建具有短期记忆能力的测试 Agent。"""

    # 创建内存版 Checkpointer
    checkpointer = InMemorySaver()

    # 创建模拟语言模型
    model = FakeListChatModel(
        responses=["模拟健康咨询回复"]
    )

    # 创建真实 Agent 执行图
    return create_agent(

        # 模拟业务模型
        model=model,

        # 本阶段不使用工具
        tools=[],

        # 启用会话状态保存
        checkpointer=checkpointer,
    )


def build_config(thread_id: str) -> dict:
    """构造 LangGraph 会话配置。"""

    return {
        "configurable": {

            # Checkpointer 根据该 ID
            # 查找对应的会话状态
            "thread_id": thread_id,
        }
    }


def invoke_agent(
    agent,
    thread_id: str,
    user_text: str,
):
    """向指定会话发送一条用户消息。"""

    return agent.invoke(

        # 每次只传入当前用户消息
        {
            "messages": [
                {
                    "role": "user",
                    "content": user_text,
                }
            ]
        },

        # 指定需要恢复的会话
        config=build_config(thread_id),
    )


# ==========================================
# 1. 首次会话状态保存测试
# ==========================================

def test_first_checkpoint(agent):
    """首次调用后应该保存会话状态。"""

    thread_id = "thread-001"

    result = invoke_agent(
        agent,
        thread_id,
        "最近总是睡不好。",
    )

    # 当前返回消息
    messages = result["messages"]

    # 一条用户消息和一条 AI 回复
    assert len(messages) == 2

    # 获取已经保存的状态快照
    snapshot = agent.get_state(
        build_config(thread_id)
    )

    # 检查 Checkpointer 保存的消息
    saved_messages = snapshot.values[
        "messages"
    ]

    assert len(saved_messages) == 2

    assert saved_messages[0].content == (
        "最近总是睡不好。"
    )

    print(
        f"\n会话ID：{thread_id}"
        f"\n保存消息数量：{len(saved_messages)}"
    )


# ==========================================
# 2. 同一个会话连续对话测试
# ==========================================

def test_same_thread_continuity(agent):
    """相同 thread_id 应该恢复历史状态。"""

    thread_id = "thread-001"

    # 第一轮对话
    invoke_agent(
        agent,
        thread_id,
        "我最近睡眠不好。",
    )

    # 第二轮对话
    result = invoke_agent(
        agent,
        thread_id,
        "那应该怎么改善？",
    )

    messages = result["messages"]

    # 两轮对话，共四条消息
    assert len(messages) == 4

    # 第一轮用户输入仍然存在
    assert messages[0].content == (
        "我最近睡眠不好。"
    )

    # 第二轮用户输入
    assert messages[2].content == (
        "那应该怎么改善？"
    )

    print("\n完整会话历史：")

    for message in messages:
        print(
            f"{message.type}: "
            f"{message.content}"
        )


# ==========================================
# 3. 不同会话状态隔离测试
# ==========================================

def test_thread_isolation(agent):
    """不同 thread_id 不应该共享会话历史。"""

    # 会话 A
    invoke_agent(
        agent,
        "thread-A",
        "我最近睡眠不好。",
    )

    # 会话 B
    result = invoke_agent(
        agent,
        "thread-B",
        "我想改善饮食。",
    )

    messages = result["messages"]

    # 会话 B 只有自己的两条消息
    assert len(messages) == 2

    assert messages[0].content == (
        "我想改善饮食。"
    )

    # 确认会话 A 的消息没有进入会话 B
    assert all(
        message.content != "我最近睡眠不好。"
        for message in messages
    )

    print(
        "\n会话 A 与会话 B 状态隔离成功"
    )


# ==========================================
# 4. 切换会话后恢复历史测试
# ==========================================

def test_switch_thread_and_resume(agent):
    """切换到其他会话后，原会话仍可继续。"""

    # 第一次进入会话 A
    invoke_agent(
        agent,
        "thread-A",
        "我最近睡眠不好。",
    )

    # 切换到会话 B
    invoke_agent(
        agent,
        "thread-B",
        "我想制定饮食计划。",
    )

    # 重新切换回会话 A
    result = invoke_agent(
        agent,
        "thread-A",
        "那有什么改善方法？",
    )

    messages = result["messages"]

    # 会话 A 应该保留两轮对话
    assert len(messages) == 4

    assert messages[0].content == (
        "我最近睡眠不好。"
    )

    assert messages[2].content == (
        "那有什么改善方法？"
    )

    # 会话 B 的内容不能混入
    assert all(
        message.content != "我想制定饮食计划。"
        for message in messages
    )

    print("\n切换会话后成功恢复原始状态")


# ==========================================
# 5. 直接读取会话历史测试
# ==========================================

def test_read_saved_state(agent):
    """无需调用模型即可读取已保存状态。"""

    thread_id = "thread-001"

    invoke_agent(
        agent,
        thread_id,
        "我最近经常熬夜。",
    )

    # 读取当前会话的状态快照
    snapshot = agent.get_state(
        build_config(thread_id)
    )

    messages = snapshot.values[
        "messages"
    ]

    # 验证消息对象类型
    assert isinstance(
        messages[0],
        HumanMessage,
    )

    assert isinstance(
        messages[1],
        AIMessage,
    )

    assert messages[0].content == (
        "我最近经常熬夜。"
    )

    print(
        f"\n状态字段："
        f"{list(snapshot.values.keys())}"
    )

    print(
        f"Checkpoint 配置：{snapshot.config}"
    )


# ==========================================
# 6. 历史 Checkpoint 测试
# ==========================================

def test_checkpoint_history(agent):
    """验证会话保存了历史状态快照。"""

    thread_id = "thread-001"

    invoke_agent(
        agent,
        thread_id,
        "第一轮健康咨询",
    )

    invoke_agent(
        agent,
        thread_id,
        "第二轮健康咨询",
    )

    # 获取历史状态快照迭代器
    history = list(
        agent.get_state_history(
            build_config(thread_id)
        )
    )

    # 应该存在多个执行状态快照
    assert len(history) > 1

    # 至少有一个历史快照包含
    # 第一轮对话完成后的状态
    assert any(
        len(
            snapshot.values.get(
                "messages", []
            )
        ) == 2
        for snapshot in history
    )

    print(
        f"\n历史Checkpoint数量："
        f"{len(history)}"
    )


# ==========================================
# 7. 不同 Checkpointer 实例隔离测试
# ==========================================

def test_new_checkpointer_has_no_old_state(
    agent,
):
    """
    验证重新创建 InMemorySaver 后，
    不会自动获得旧会话状态。
    """

    thread_id = "thread-001"

    # 原 Agent 保存一轮对话
    invoke_agent(
        agent,
        thread_id,
        "原来的健康咨询",
    )

    # 创建新的内存 Checkpointer
    new_checkpointer = InMemorySaver()

    # 创建新的 Agent
    new_agent = create_agent(

        model=FakeListChatModel(
            responses=["新的回复"]
        ),

        tools=[],

        checkpointer=new_checkpointer,
    )

    # 使用相同的 thread_id
    result = invoke_agent(
        new_agent,
        thread_id,
        "新的健康咨询",
    )

    messages = result["messages"]

    # 新 Checkpointer 不包含旧状态
    assert len(messages) == 2

    assert messages[0].content == (
        "新的健康咨询"
    )

    print(
        "\n新的内存 Checkpointer "
        "不会继承旧会话状态"
    )