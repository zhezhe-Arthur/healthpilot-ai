import json
from contextlib import contextmanager
from contextvars import ContextVar

from app.memory.context_loader import ContextMessage

from app.middleware.safety_middleware import (
    require_input_pass,
)


_approved_contexts: ContextVar[frozenset[str] | None] = ContextVar(
    "approved_contexts", default=None,
)


@contextmanager
def _context_review_scope():
    """仅在一个受会话锁保护的请求内复用完全相同的组合审查。"""
    token = _approved_contexts.set(frozenset())
    try:
        yield
    finally:
        _approved_contexts.reset(token)


def require_context_pass(
    user_text: str,
    history: list[ContextMessage],
) -> None:
    """
    对历史上下文与当前输入进行组合安全审查。

    调用前必须已经完成当前用户输入的安全审查。
    """

    # 没有历史消息，不重复审查当前输入
    if not history:
        return

    # 构造组合上下文
    payload = {
        "history": [
            message.model_dump(mode="json")
            for message in history
        ],
        "current_input": user_text,
    }

    # 序列化为 JSON
    context_text = json.dumps(
        payload,
        ensure_ascii=False,
    )

    approved = _approved_contexts.get()
    if approved is not None and context_text in approved:
        return

    # 只缓存 PASS；失败结果不得用于后续执行，缓存随请求结束清除。
    require_input_pass(context_text)
    if approved is not None:
        _approved_contexts.set(approved | {context_text})
