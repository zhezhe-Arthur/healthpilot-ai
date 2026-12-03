import json

from app.memory.context_loader import ContextMessage

from app.middleware.safety_middleware import (
    require_input_pass,
)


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

    # 复用已有安全护栏
    # 安全异常直接向上层传播
    require_input_pass(context_text)