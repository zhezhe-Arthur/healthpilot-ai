
import json

from unittest.mock import Mock

import pytest

from app.memory import context_guard

from app.memory.context_loader import (
    ContextMessage,
)


# ==========================================
# 1. 没有历史消息时，跳过组合安全审查
# ==========================================

def test_empty_history_skips_guard(
    monkeypatch,
):
    """
    当前输入已经经过 Runtime 安全审查。

    如果没有历史消息，
    不需要重复调用安全模型。
    """

    # 创建模拟安全护栏
    guard = Mock()

    # 替换真实安全护栏函数
    monkeypatch.setattr(
        context_guard,
        "require_input_pass",
        guard,
    )

    # 执行上下文安全审查
    context_guard.require_context_pass(
        "最近睡眠不好",
        [],
    )

    # 验证没有重复调用安全护栏
    guard.assert_not_called()


# ==========================================
# 2. 存在历史时，审查完整组合上下文
# ==========================================

def test_guard_checks_complete_context(
    monkeypatch,
):
    """
    验证安全护栏能够收到完整的历史消息
    以及当前用户输入。
    """

    # 创建模拟安全护栏
    guard = Mock()

    monkeypatch.setattr(
        context_guard,
        "require_input_pass",
        guard,
    )

    # 构造历史对话
    history = [
        ContextMessage(
            role="user",
            content="我每天跑步30分钟",
        ),
        ContextMessage(
            role="assistant",
            content="可以适当减少运动时间",
        ),
    ]

    # 当前用户输入
    user_text = "那就改成20分钟"

    # 执行组合安全审查
    context_guard.require_context_pass(
        user_text,
        history,
    )

    # 安全护栏必须执行一次
    guard.assert_called_once()

    # 获取实际传递给安全护栏的参数
    text = guard.call_args.args[0]

    # 将 JSON 字符串转换为字典
    payload = json.loads(text)

    # 验证当前用户输入完整保留
    assert payload["current_input"] == (
        user_text
    )

    # 验证完整历史消息
    assert payload["history"] == [
        {
            "role": "user",
            "content": "我每天跑步30分钟",
        },
        {
            "role": "assistant",
            "content": "可以适当减少运动时间",
        },
    ]

    print("\n提交给安全护栏的组合上下文：")

    print(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )
    )


# ==========================================
# 3. 安全审查异常必须向上层传播
# ==========================================

def test_guard_exception_propagates(
    monkeypatch,
):
    """
    当安全审查发生异常时，
    Context Guard 不能吞掉异常。

    必须交给 Runtime 统一处理，
    防止未经审查的上下文进入 L2。
    """

    # 模拟安全审查服务异常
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

    # 构造历史消息
    history = [
        ContextMessage(
            role="user",
            content="历史健康咨询",
        ),
    ]

    # 验证异常能够正常向上传递
    with pytest.raises(
        RuntimeError,
        match="模拟安全服务异常",
    ):

        context_guard.require_context_pass(
            "继续咨询",
            history,
        )

    # 验证安全护栏确实执行过
    guard.assert_called_once()
