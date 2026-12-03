import json

from unittest.mock import Mock

import pytest

from app.memory import context_guard

from app.memory.context_loader import (
    ContextMessage,
)


def test_empty_history_skips_guard(
    monkeypatch,
):
    """没有历史时，不重复执行安全审查。"""

    guard = Mock()

    monkeypatch.setattr(
        context_guard,
        "require_input_pass",
        guard,
    )

    context_guard.require_context_pass(
        "最近睡眠不好",
        [],
    )

    guard.assert_not_called()


def test_guard_checks_complete_context(
    monkeypatch,
):
    """安全护栏必须接收到完整上下文。"""

    guard = Mock()

    monkeypatch.setattr(
        context_guard,
        "require_input_pass",
        guard,
    )

    history = [
        ContextMessage(
            role="user",
            content="我每天跑步30分钟",
        )
    ]

    context_guard.require_context_pass(
        "那就改成20分钟",
        history,
    )

    guard.assert_called_once()

    # 获取实际提交给安全护栏的 JSON
    text = guard.call_args.args[0]

    payload = json.loads(text)

    assert payload["current_input"] == (
        "那就改成20分钟"
    )

    assert payload["history"] == [
        {
            "role": "user",
            "content": "我每天跑步30分钟",
        }
    ]


def test_guard_exception_propagates(
    monkeypatch,
):
    """安全审查异常不能被上下文模块吞掉。"""

    guard = Mock(
        side_effect=RuntimeError(
            "模拟安全服务异常"
        )
    )

    monkeypatch.setattr(
        context_guard,
        "require_input_pass",
        guard,
    )

    history = [
        ContextMessage(
            role="user",
            content="历史健康咨询",
        )
    ]

    with pytest.raises(RuntimeError):

        context_guard.require_context_pass(
            "继续咨询",
            history,
        )