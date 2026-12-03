from unittest.mock import Mock

import pytest

from app import runtime

from app.memory.context_loader import (
    ContextMessage,
    ConversationContext,
)

from app.schemas.intent import (
    IntentResult,
    IntentType,
    IntentSource,
)


@pytest.fixture
def history():

    return [
        ContextMessage(
            role="user",
            content="我每天跑步30分钟",
        ),
        ContextMessage(
            role="assistant",
            content="可以适当减少运动时间",
        ),
    ]


def test_new_thread_skips_history(
    monkeypatch,
):
    """新会话不读取 Checkpointer。"""

    loader = Mock()

    monkeypatch.setattr(
        runtime,
        "load_safe_conversation_context",
        loader,
    )

    result = runtime._load_intent_history(

        "健康咨询",

        None,
    )

    assert result == []

    loader.assert_not_called()


def test_safe_history_loaded(
    monkeypatch,
    history,
):
    """读取安全历史并进行组合审查。"""

    loader = Mock(
        return_value=ConversationContext(
            thread_id="thread-A",
            messages=history,
        )
    )

    guard = Mock()

    monkeypatch.setattr(
        runtime,
        "load_safe_conversation_context",
        loader,
    )

    monkeypatch.setattr(
        runtime,
        "require_context_pass",
        guard,
    )

    result = runtime._load_intent_history(

        "那就改成20分钟",

        "thread-A",
    )

    assert result == history

    loader.assert_called_once_with(
        "thread-A",
        agent=None,
        registry=runtime.safe_checkpoint_registry,
    )

    guard.assert_called_once_with(
        "那就改成20分钟",
        history,
    )


def test_history_load_failure(
    monkeypatch,
):
    """历史读取失败不能继续执行分类。"""

    loader = Mock(
        return_value=ConversationContext(
            loaded=False,
            error="模拟读取失败",
        )
    )

    guard = Mock()

    monkeypatch.setattr(
        runtime,
        "load_safe_conversation_context",
        loader,
    )

    monkeypatch.setattr(
        runtime,
        "require_context_pass",
        guard,
    )

    with pytest.raises(RuntimeError):

        runtime._load_intent_history(
            "继续之前的咨询",
            "thread-A",
        )

    guard.assert_not_called()


def test_no_safe_history_skips_guard(
    monkeypatch,
):
    """没有安全指针时，不恢复未提交历史。"""

    loader = Mock(
        return_value=ConversationContext(
            thread_id="thread-A",
            messages=[],
            loaded=True,
        )
    )

    guard = Mock()

    monkeypatch.setattr(
        runtime,
        "load_safe_conversation_context",
        loader,
    )

    monkeypatch.setattr(
        runtime,
        "require_context_pass",
        guard,
    )

    result = runtime._load_intent_history(
        "新的健康咨询",
        "thread-A",
    )

    assert result == []

    guard.assert_not_called()


def test_runtime_greeting_skips_history(
    monkeypatch,
):
    """真实 Resolver 的 L1 短路应跳过历史读取。"""

    loader = Mock()

    monkeypatch.setattr(
        runtime,
        "require_input_pass",
        Mock(),
    )

    monkeypatch.setattr(
        runtime,
        "_load_intent_history",
        loader,
    )

    result = runtime.run_request(

        "你好",

        thread_id="thread-A",
    )

    assert result.status == "READY"

    assert result.route.target.value == "GREETING"

    loader.assert_not_called()


def test_runtime_context_load_failure(
    monkeypatch,
):
    """历史读取异常时禁止执行业务 Agent。"""

    monkeypatch.setattr(
        runtime,
        "require_input_pass",
        Mock(),
    )

    monkeypatch.setattr(
        runtime,
        "_load_intent_history",
        Mock(
            side_effect=RuntimeError(
                "模拟历史读取失败"
            )
        ),
    )

    health = Mock()

    weekly = Mock()

    monkeypatch.setattr(
        runtime,
        "run_health_chat",
        health,
    )

    monkeypatch.setattr(
        runtime,
        "run_weekly_plan",
        weekly,
    )

    result = runtime.run_request(

        "那就改成20分钟吧",

        thread_id="thread-A",
    )

    assert result.status == "REVIEW"

    assert result.data is None

    health.assert_not_called()

    weekly.assert_not_called()


def test_runtime_context_reaches_l2(
    monkeypatch,
    history,
):
    """验证 Runtime → Resolver → L2 的历史传递。"""

    from app.intent import resolver

    monkeypatch.setattr(
        runtime,
        "require_input_pass",
        Mock(),
    )

    loader = Mock(return_value=history)

    monkeypatch.setattr(
        runtime,
        "_load_intent_history",
        loader,
    )

    classifier = Mock(
        return_value=IntentResult(
            intent=IntentType.HEALTH_CHAT,
            source=IntentSource.SMALL_LLM,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        classifier,
    )

    # 隔离实际 Agent 执行，
    # 本测试只验证上下文分类链路
    health = Mock(
        return_value=runtime.RuntimeResult(
            status="READY",
            data="模拟健康咨询回复",
            thread_id="thread-A",
        )
    )

    monkeypatch.setattr(
        runtime,
        "run_health_chat",
        health,
    )

    user_text = "那就改成20分钟吧"

    result = runtime.run_request(

        user_text,

        thread_id="thread-A",
    )

    assert result.status == "READY"

    assert result.thread_id == "thread-A"

    loader.assert_called_once_with(

        user_text,

        "thread-A",

        agent=None,
        registry=runtime.safe_checkpoint_registry,
    )

    classifier.assert_called_once_with(

        user_text,

        history=history,
    )

    health.assert_called_once()
