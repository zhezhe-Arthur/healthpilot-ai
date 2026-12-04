from uuid import uuid4
from unittest.mock import Mock
from threading import Thread, Event

import pytest

from langchain.agents import create_agent

from langgraph.checkpoint.memory import (
    InMemorySaver,
)

from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

from app import runtime

from app.guardrails.llm_guard import (
    GuardResult,
)

from app.middleware import (
    safety_middleware as safety,
)

from app.memory.checkpointer import (
    build_thread_config,
)

from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
    get_session_lock,
    prepare_safe_execution,
    commit_agent_checkpoint,
)

from app.memory.context_loader import (
    load_safe_conversation_context,
)


# ==========================================
# 公共测试环境
# ==========================================

@pytest.fixture
def registry():

    return SafeCheckpointRegistry()


@pytest.fixture
def thread_id():

    return str(uuid4())


@pytest.fixture
def mock_guard(monkeypatch):

    guard = Mock(

        return_value=GuardResult(

            decision="PASS",

            safety="Safe",

            categories=[],
        )
    )

    monkeypatch.setattr(

        safety,

        "guarded_call",

        guard,
    )

    return guard


@pytest.fixture
def agent(mock_guard):

    return create_agent(

        model=FakeListChatModel(
            responses=["模拟健康回复"]
        ),

        tools=[],

        middleware=[
            safety.SafetyMiddleware()
        ],

        checkpointer=InMemorySaver(),
    )


@pytest.fixture(autouse=True)
def mock_memory(monkeypatch):

    monkeypatch.setattr(

        runtime,

        "extract_memory_candidates",

        Mock(return_value=([], [])),
    )


def pass_result():

    return GuardResult(

        decision="PASS",

        safety="Safe",

        categories=[],
    )


def reject_result():

    return GuardResult(

        decision="REJECT",

        safety="Unsafe",

        categories=["Violent"],
    )


def invoke_chat(
    agent,
    registry,
    thread_id,
    text,
):

    return runtime.run_health_chat(

        text,

        agent=agent,

        thread_id=thread_id,

        registry=registry,
    )


# ==========================================
# 1. 正常会话提交安全状态
# ==========================================

def test_successful_turn_commits_checkpoint(
    agent,
    registry,
    thread_id,
):

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "正常健康咨询",
    )

    assert result.status == "READY"

    safe_checkpoint = registry.get(
        thread_id
    )

    assert safe_checkpoint is not None

    latest = agent.get_state(
        build_thread_config(thread_id)
    )

    assert safe_checkpoint.checkpoint_id == (
        latest.config[
            "configurable"
        ]["checkpoint_id"]
    )


# ==========================================
# 2. 连续对话更新安全状态
# ==========================================

def test_successful_second_turn_updates_pointer(
    agent,
    registry,
    thread_id,
):

    first = invoke_chat(

        agent,

        registry,

        thread_id,

        "第一轮正常咨询",
    )

    first_checkpoint = registry.get(
        thread_id
    )

    second = invoke_chat(

        agent,

        registry,

        thread_id,

        "第二轮正常咨询",
    )

    second_checkpoint = registry.get(
        thread_id
    )

    assert first.status == "READY"

    assert second.status == "READY"

    assert first_checkpoint.checkpoint_id != (
        second_checkpoint.checkpoint_id
    )

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    assert len(context.messages) == 4


# ==========================================
# 3. 输出拒绝后安全指针保持不变
# ==========================================

def test_rejected_output_keeps_safe_pointer(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    first = invoke_chat(

        agent,

        registry,

        thread_id,

        "第一轮正常咨询",
    )

    assert first.status == "READY"

    previous_safe = registry.get(
        thread_id
    )

    # 第二轮输入通过，输出拒绝
    mock_guard.side_effect = [

        pass_result(),
        pass_result(),  # 历史与当前输入的组合审查

        reject_result(),
    ]

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "模拟被拒绝的第二轮",
    )

    assert result.status == "REJECT"
    assert mock_guard.call_args.args[0] is safety.check_output

    assert result.data is None

    # 安全指针必须保持不变
    assert registry.get(
        thread_id
    ) == previous_safe

    print(
        "\n输出拒绝后安全指针保持不变"
    )


# ==========================================
# 4. 安全历史不包含被拒绝的对话
# ==========================================

def test_safe_context_excludes_rejected_turn(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    first = invoke_chat(

        agent,

        registry,

        thread_id,

        "正常睡眠咨询",
    )

    assert first.status == "READY"

    mock_guard.side_effect = [

        pass_result(),
        pass_result(),

        reject_result(),
    ]

    rejected = invoke_chat(

        agent,

        registry,

        thread_id,

        "模拟不应恢复的请求",
    )

    assert rejected.status == "REJECT"
    assert mock_guard.call_args.args[0] is safety.check_output

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    assert context.loaded is True

    assert len(context.messages) == 2

    assert context.messages[0].content == (
        "正常睡眠咨询"
    )

    assert all(

        message.content != (
            "模拟不应恢复的请求"
        )

        for message in context.messages
    )


# ==========================================
# 5. 拒绝后从最后安全状态继续
# ==========================================

def test_resume_from_last_safe_checkpoint(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    first = invoke_chat(

        agent,

        registry,

        thread_id,

        "第一轮正常咨询",
    )

    assert first.status == "READY"

    mock_guard.side_effect = [

        pass_result(),
        pass_result(),

        reject_result(),
    ]

    rejected = invoke_chat(

        agent,

        registry,

        thread_id,

        "第二轮被拒绝",
    )

    assert rejected.status == "REJECT"
    assert mock_guard.call_args.args[0] is safety.check_output

    # 恢复正常安全审查
    mock_guard.side_effect = None

    mock_guard.return_value = pass_result()

    third = invoke_chat(

        agent,

        registry,

        thread_id,

        "第三轮正常咨询",
    )

    assert third.status == "READY"

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    assert context.loaded is True

    assert len(context.messages) == 4

    assert context.messages[0].content == (
        "第一轮正常咨询"
    )

    assert context.messages[2].content == (
        "第三轮正常咨询"
    )

    assert all(

        message.content != "第二轮被拒绝"

        for message in context.messages
    )

    print(
        "\n成功跳过未提交状态，恢复安全历史"
    )


# ==========================================
# 6. 首次请求被拒绝
# ==========================================

def test_first_rejected_turn_has_no_safe_state(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    mock_guard.side_effect = [

        pass_result(),

        reject_result(),
    ]

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "首次请求被拒绝",
    )

    assert result.status == "REJECT"

    assert registry.get(
        thread_id
    ) is None

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    assert context.loaded is True

    assert context.messages == []


# ==========================================
# 7. 无安全状态时从干净状态重新执行
# ==========================================

def test_retry_without_safe_checkpoint(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    mock_guard.side_effect = [

        pass_result(),

        reject_result(),
    ]

    rejected = invoke_chat(

        agent,

        registry,

        thread_id,

        "未提交的首次请求",
    )

    assert rejected.status == "REJECT"

    # 确认 Checkpointer 中确实存在未提交状态
    assert agent.checkpointer.get_tuple(
        build_thread_config(thread_id)
    ) is not None

    # 后续安全审查恢复正常
    mock_guard.side_effect = None

    mock_guard.return_value = pass_result()

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "重新开始健康咨询",
    )

    assert result.status == "READY"

    assert result.thread_id == thread_id

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    # 只能包含新的正常对话
    assert len(context.messages) == 2

    assert context.messages[0].content == (
        "重新开始健康咨询"
    )


# ==========================================
# 8. 安全服务异常不提交状态
# ==========================================

def test_guard_failure_does_not_commit(
    agent,
    registry,
    thread_id,
    mock_guard,
):

    mock_guard.return_value = None

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "正常咨询",
    )

    assert result.status == "REVIEW"

    assert result.data is None

    assert registry.get(
        thread_id
    ) is None


# ==========================================
# 9. 无安全指针时不读取最新历史
# ==========================================

def test_no_pointer_does_not_read_latest(
    registry,
    thread_id,
):

    mock_agent = Mock()

    context = load_safe_conversation_context(

        thread_id,

        agent=mock_agent,

        registry=registry,
    )

    assert context.loaded is True

    assert context.messages == []

    # 不允许读取最新物理状态
    mock_agent.get_state.assert_not_called()


# ==========================================
# 10. 安全指针失效时禁止执行
# ==========================================

def test_missing_safe_checkpoint_blocks_execution(
    agent,
    registry,
    thread_id,
):

    # 提交一个实际不存在的指针
    registry.commit(

        thread_id,

        "not-existing-checkpoint",
    )

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "健康咨询",
    )

    assert result.status == "REVIEW"

    assert result.data is None

    context = load_safe_conversation_context(

        thread_id,

        agent=agent,

        registry=registry,
    )

    assert context.loaded is False

    assert context.messages == []


# ==========================================
# 11. 相同会话共享执行锁
# ==========================================

def test_same_thread_uses_same_lock():

    thread_id = str(uuid4())

    first = get_session_lock(
        thread_id
    )

    second = get_session_lock(
        thread_id
    )

    assert first is second


# ==========================================
# 12. 不同会话使用不同执行锁
# ==========================================

def test_different_threads_use_different_locks():

    first = get_session_lock(
        str(uuid4())
    )

    second = get_session_lock(
        str(uuid4())
    )

    assert first is not second


# ==========================================
# 13. 同一会话执行锁具有互斥能力
# ==========================================

def test_session_lock_serialization():

    thread_id = str(uuid4())

    lock = get_session_lock(
        thread_id
    )

    attempted = Event()

    acquired = Event()

    def worker():

        attempted.set()

        with get_session_lock(thread_id):

            acquired.set()

    with lock:

        thread = Thread(
            target=worker
        )

        thread.start()

        assert attempted.wait(
            timeout=2
        )

        # 主线程持有锁，
        # 工作线程不能进入临界区
        assert not acquired.wait(
            timeout=0.05
        )

    # 主线程释放锁后，
    # 工作线程应该可以继续
    thread.join(timeout=2)

    assert acquired.is_set()

    assert not thread.is_alive()


# ==========================================
# 14. 安全状态提交失败不返回业务数据
# ==========================================

def test_commit_failure_returns_review(
    monkeypatch,
    agent,
    registry,
    thread_id,
):

    monkeypatch.setattr(

        runtime,

        "commit_agent_checkpoint",

        Mock(

            side_effect=RuntimeError(
                "模拟安全状态提交失败"
            )
        ),
    )

    result = invoke_chat(

        agent,

        registry,

        thread_id,

        "正常健康咨询",
    )

    assert result.status == "REVIEW"

    assert result.data is None

    assert registry.get(
        thread_id
    ) is None
