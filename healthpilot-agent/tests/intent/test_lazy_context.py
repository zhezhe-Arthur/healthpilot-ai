from unittest.mock import Mock

from app.intent import resolver

from app.memory.context_loader import (
    ContextMessage,
)

from app.schemas.intent import (
    IntentResult,
    IntentType,
    IntentSource,
)


def test_l1_does_not_load_history(
    monkeypatch,
):
    """L1 明确匹配时，不读取历史。"""

    loader = Mock()

    classifier = Mock()

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        classifier,
    )

    result = resolver.resolve_intent(

        "你好",

        history_loader=loader,
    )

    assert result.intent == IntentType.GREETING

    loader.assert_not_called()

    classifier.assert_not_called()


def test_l2_loads_history(monkeypatch):
    """L1 未匹配时，按需加载历史。"""

    history = [
        ContextMessage(
            role="user",
            content="我想调整运动计划",
        ),
        ContextMessage(
            role="assistant",
            content="希望调整为多久？",
        ),
    ]

    loader = Mock(
        return_value=history
    )

    classifier = Mock(
        return_value=IntentResult(
            intent=IntentType.ADJUST_PLAN,
            source=IntentSource.SMALL_LLM,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        classifier,
    )

    result = resolver.resolve_intent(

        "那就改成20分钟吧",

        history_loader=loader,
    )

    assert result.intent == IntentType.ADJUST_PLAN

    loader.assert_called_once_with()

    classifier.assert_called_once_with(
        "那就改成20分钟吧",
        history=history,
    )


def test_explicit_history_has_priority(
    monkeypatch,
):
    """显式提供历史时，不重复加载。"""

    history = [
        ContextMessage(
            role="user",
            content="我最近睡不好",
        )
    ]

    loader = Mock()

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

    resolver.resolve_intent(

        "那应该怎么改善",

        history=history,

        history_loader=loader,
    )

    loader.assert_not_called()

    classifier.assert_called_once_with(
        "那应该怎么改善",
        history=history,
    )


def test_empty_loaded_history(
    monkeypatch,
):
    """没有历史时，兼容原有 L2 调用方式。"""

    loader = Mock(return_value=[])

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

    resolver.resolve_intent(

        "最近睡眠不好",

        history_loader=loader,
    )

    loader.assert_called_once_with()

    classifier.assert_called_once_with(
        "最近睡眠不好"
    )


def test_explicit_empty_history_skips_loader(monkeypatch):
    loader = Mock(side_effect=AssertionError("显式空历史不能触发加载"))
    classifier = Mock(return_value=IntentResult(
        intent=IntentType.HEALTH_CHAT, source=IntentSource.SMALL_LLM,
    ))
    monkeypatch.setattr(resolver, "classify_with_small_llm", classifier)
    result = resolver.resolve_intent("最近睡眠不好", history=[], history_loader=loader)
    assert result.intent == IntentType.HEALTH_CHAT
    loader.assert_not_called()
    classifier.assert_called_once_with("最近睡眠不好")
