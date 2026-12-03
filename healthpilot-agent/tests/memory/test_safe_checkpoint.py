import pytest

from pydantic import ValidationError

from langchain.agents import create_agent

from langgraph.checkpoint.memory import (
    InMemorySaver,
)

from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

from app.memory.checkpointer import (
    build_thread_config,
)

from app.memory.safe_checkpoint import (
    SafeCheckpoint,
    SafeCheckpointRegistry,
)


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def registry():

    # 每个测试使用独立注册表
    return SafeCheckpointRegistry()


@pytest.fixture
def agent():

    # 真实 Agent 执行图
    # 真实 Checkpointer
    # 模拟业务模型
    return create_agent(

        model=FakeListChatModel(
            responses=["模拟回复"]
        ),

        tools=[],

        checkpointer=InMemorySaver(),
    )


def invoke_agent(agent, config, text):
    """使用指定状态配置执行 Agent。"""

    return agent.invoke(

        {
            "messages": [
                {
                    "role": "user",
                    "content": text,
                }
            ]
        },

        config=config,
    )


def commit_snapshot(
    registry,
    agent,
    thread_id,
):
    """
    测试辅助函数。

    模拟可信 Runtime 在业务审查通过后
    提交当前状态快照。
    """

    snapshot = agent.get_state(
        build_thread_config(
            thread_id
        )
    )

    configurable = snapshot.config[
        "configurable"
    ]

    return registry.commit(

        thread_id=thread_id,

        checkpoint_id=configurable[
            "checkpoint_id"
        ],

        checkpoint_ns=configurable.get(
            "checkpoint_ns",
            "",
        ),
    )


# ==========================================
# 1. 新会话没有安全状态
# ==========================================

def test_empty_registry(registry):

    assert registry.get(
        "thread-A"
    ) is None

    assert registry.exists(
        "thread-A"
    ) is False

    assert registry.build_safe_config(
        "thread-A"
    ) is None


# ==========================================
# 2. 提交安全 Checkpoint
# ==========================================

def test_commit_checkpoint(registry):

    result = registry.commit(

        thread_id="thread-A",

        checkpoint_id="checkpoint-001",
    )

    assert isinstance(
        result,
        SafeCheckpoint,
    )

    assert result.thread_id == (
        "thread-A"
    )

    assert result.checkpoint_id == (
        "checkpoint-001"
    )

    assert registry.get(
        "thread-A"
    ) == result

    assert registry.exists(
        "thread-A"
    )


# ==========================================
# 3. 更新最后一个安全状态
# ==========================================

def test_update_safe_checkpoint(
    registry,
):

    registry.commit(
        "thread-A",
        "checkpoint-001",
    )

    registry.commit(
        "thread-A",
        "checkpoint-002",
    )

    result = registry.get(
        "thread-A"
    )

    assert result.checkpoint_id == (
        "checkpoint-002"
    )


# ==========================================
# 4. 不同会话状态隔离
# ==========================================

def test_registry_thread_isolation(
    registry,
):

    registry.commit(
        "thread-A",
        "checkpoint-A",
    )

    registry.commit(
        "thread-B",
        "checkpoint-B",
    )

    assert registry.get(
        "thread-A"
    ).checkpoint_id == (
        "checkpoint-A"
    )

    assert registry.get(
        "thread-B"
    ).checkpoint_id == (
        "checkpoint-B"
    )


# ==========================================
# 5. 安全状态不可直接修改
# ==========================================

def test_safe_checkpoint_immutable(
    registry,
):

    checkpoint = registry.commit(

        "thread-A",

        "checkpoint-001",
    )

    with pytest.raises(ValidationError):

        checkpoint.checkpoint_id = (
            "checkpoint-002"
        )


# ==========================================
# 6. 构造安全状态配置
# ==========================================

def test_build_safe_config(
    registry,
):

    registry.commit(

        thread_id="thread-A",

        checkpoint_id="checkpoint-001",

        checkpoint_ns="",
    )

    config = registry.build_safe_config(
        "thread-A"
    )

    assert config == {

        "configurable": {

            "thread_id": "thread-A",

            "checkpoint_id":
                "checkpoint-001",

            "checkpoint_ns": "",
        }
    }


# ==========================================
# 7. 删除安全状态指针
# ==========================================

def test_remove_checkpoint(registry):

    registry.commit(
        "thread-A",
        "checkpoint-001",
    )

    registry.commit(
        "thread-B",
        "checkpoint-002",
    )

    registry.remove(
        "thread-A"
    )

    assert registry.get(
        "thread-A"
    ) is None

    # 其他会话不能受到影响
    assert registry.get(
        "thread-B"
    ) is not None


# ==========================================
# 8. 无效会话标识测试（4条）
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
def test_invalid_thread_id(
    registry,
    thread_id,
):

    with pytest.raises(ValueError):

        registry.commit(
            thread_id,
            "checkpoint-001",
        )


# ==========================================
# 9. 无效 Checkpoint ID（3条）
# ==========================================

@pytest.mark.parametrize(
    "checkpoint_id",
    [
        "",
        "   ",
        None,
    ],
)
def test_invalid_checkpoint_id(
    registry,
    checkpoint_id,
):

    with pytest.raises(ValueError):

        registry.commit(
            "thread-A",
            checkpoint_id,
        )

    assert registry.get(
        "thread-A"
    ) is None


# ==========================================
# 10. 失败后不更新安全状态
# ==========================================

def test_failed_turn_keeps_safe_pointer(
    registry,
    agent,
):

    thread_id = "thread-A"

    config = build_thread_config(
        thread_id
    )

    # 第一轮：模拟正常通过安全审查
    invoke_agent(
        agent,
        config,
        "正常健康咨询",
    )

    first = commit_snapshot(
        registry,
        agent,
        thread_id,
    )

    # 第二轮：模拟生成了不应提交的状态
    invoke_agent(
        agent,
        config,
        "模拟未通过安全审查的请求",
    )

    # 不调用 registry.commit()

    # 获取物理存储中的最新状态
    latest = agent.get_state(
        config
    )

    latest_id = latest.config[
        "configurable"
    ]["checkpoint_id"]

    # 最新物理状态已经发生变化
    assert latest_id != (
        first.checkpoint_id
    )

    # 但安全指针仍然保持不变
    assert registry.get(
        thread_id
    ).checkpoint_id == (
        first.checkpoint_id
    )


# ==========================================
# 11. 读取指定安全历史状态
# ==========================================

def test_read_safe_checkpoint(
    registry,
    agent,
):

    thread_id = "thread-A"

    config = build_thread_config(
        thread_id
    )

    # 第一轮正常对话
    invoke_agent(
        agent,
        config,
        "正常睡眠咨询",
    )

    commit_snapshot(
        registry,
        agent,
        thread_id,
    )

    # 第二轮模拟不安全状态
    invoke_agent(
        agent,
        config,
        "模拟不安全状态",
    )

    # 使用安全指针读取历史状态
    safe_config = (
        registry.build_safe_config(
            thread_id
        )
    )

    snapshot = agent.get_state(
        safe_config
    )

    messages = snapshot.values[
        "messages"
    ]

    # 安全历史只包含第一轮
    assert len(messages) == 2

    assert messages[0].content == (
        "正常睡眠咨询"
    )

    assert all(

        message.content != (
            "模拟不安全状态"
        )

        for message in messages
    )


# ==========================================
# 12. 从安全状态继续执行
# ==========================================

def test_continue_from_safe_checkpoint(
    registry,
    agent,
):

    thread_id = "thread-A"

    config = build_thread_config(
        thread_id
    )

    # 第一轮正常执行
    invoke_agent(
        agent,
        config,
        "第一轮正常健康咨询",
    )

    commit_snapshot(
        registry,
        agent,
        thread_id,
    )

    # 第二轮产生不应提交的状态
    invoke_agent(
        agent,
        config,
        "模拟被拒绝的第二轮",
    )

    # 第三轮从最后一个安全状态开始
    safe_config = (
        registry.build_safe_config(
            thread_id
        )
    )

    result = invoke_agent(

        agent,

        safe_config,

        "新的正常健康咨询",
    )

    messages = result["messages"]

    # 保留第一轮和新的正常请求
    assert len(messages) == 4

    assert messages[0].content == (
        "第一轮正常健康咨询"
    )

    assert messages[2].content == (
        "新的正常健康咨询"
    )

    # 被拒绝的第二轮没有进入当前分支
    assert all(

        message.content != (
            "模拟被拒绝的第二轮"
        )

        for message in messages
    )

    print(
        "\n成功从安全 Checkpoint "
        "创建新的执行分支"
    )

    for message in messages:

        print(
            f"{message.type}: "
            f"{message.content}"
        )


# ==========================================
# 13. 首次请求失败时没有安全状态
# ==========================================

def test_first_turn_not_committed(
    registry,
    agent,
):

    thread_id = "thread-A"

    # 模拟首次执行产生中间状态
    invoke_agent(

        agent,

        build_thread_config(
            thread_id
        ),

        "模拟未通过安全审查的首次请求",
    )

    # 实际 Checkpointer 中已经存在数据
    snapshot = agent.get_state(
        build_thread_config(
            thread_id
        )
    )

    assert snapshot.values.get(
        "messages"
    )

    # 但不存在已经确认安全的状态
    assert registry.get(
        thread_id
    ) is None

    assert registry.build_safe_config(
        thread_id
    ) is None