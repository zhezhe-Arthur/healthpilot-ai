
from unittest.mock import Mock

import pytest

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
)

from app.services.out_of_scope import (
    generate_out_of_scope_answer,
    SYSTEM_PROMPT,
)


# ==========================================
# 1. 正常非健康知识问答
# ==========================================

def test_generate_answer():
    """验证普通模型回答能够正常返回。"""

    model = Mock()

    model.invoke.return_value = AIMessage(
        content="Redis 是一种以内存为主的数据存储系统。"
    )

    result = generate_out_of_scope_answer(
        "Redis是什么？",
        model=model,
    )

    assert result == (
        "Redis 是一种以内存为主的数据存储系统。"
    )

    model.invoke.assert_called_once()

    print("\n模型回答：", result)


# ==========================================
# 2. 验证模型输入结构
# ==========================================

def test_model_messages():
    """模型只能收到系统提示词和当前用户输入。"""

    model = Mock()

    model.invoke.return_value = AIMessage(
        content="Python是一种编程语言。"
    )

    generate_out_of_scope_answer(
        "Python是什么？",
        model=model,
    )

    # 获取实际传递给模型的消息列表
    messages = model.invoke.call_args.args[0]

    # 只允许两条消息
    assert len(messages) == 2

    # 第一条必须是系统消息
    assert isinstance(
        messages[0],
        SystemMessage,
    )

    assert messages[0].content == (
        SYSTEM_PROMPT
    )

    # 第二条必须是当前用户输入
    assert isinstance(
        messages[1],
        HumanMessage,
    )

    assert messages[1].content == (
        "Python是什么？"
    )


# ==========================================
# 3. 空输入校验（3条）
# ==========================================

@pytest.mark.parametrize(
    "user_text",
    ["", "   ", "\n"],
)
def test_empty_input(user_text):
    """空输入不得调用模型。"""

    model = Mock()

    with pytest.raises(
        ValueError,
        match="输入不能为空",
    ):

        generate_out_of_scope_answer(
            user_text,
            model=model,
        )

    model.invoke.assert_not_called()


# ==========================================
# 4. 模型输出去除首尾空白
# ==========================================

def test_strip_answer():

    model = Mock()

    model.invoke.return_value = AIMessage(
        content="  北京是中国的首都。  "
    )

    result = generate_out_of_scope_answer(
        "中国首都是哪里？",
        model=model,
    )

    assert result == "北京是中国的首都。"


# ==========================================
# 5. 模型返回空内容（3条）
# ==========================================

@pytest.mark.parametrize(
    "content",
    ["", "   ", "\n"],
)
def test_empty_model_response(content):

    model = Mock()

    model.invoke.return_value = AIMessage(
        content=content,
    )

    with pytest.raises(
        ValueError,
        match="返回空内容",
    ):

        generate_out_of_scope_answer(
            "Python是什么？",
            model=model,
        )


# ==========================================
# 6. 模型响应类型错误
# ==========================================

def test_invalid_response_type():

    model = Mock()

    # 模型错误地返回普通字符串
    model.invoke.return_value = "错误响应"

    with pytest.raises(
        ValueError,
        match="响应类型错误",
    ):

        generate_out_of_scope_answer(
            "Python是什么？",
            model=model,
        )


# ==========================================
# 7. 禁止工具调用
# ==========================================

def test_tool_call_rejected():

    model = Mock()

    # 模拟模型试图发起健康数据查询
    model.invoke.return_value = AIMessage(

        content="",

        tool_calls=[
            {
                "name": "query_health_profile",
                "args": {},
                "id": "test-call-1",
            }
        ],
    )

    with pytest.raises(
        ValueError,
        match="不允许工具调用",
    ):

        generate_out_of_scope_answer(
            "Python是什么？",
            model=model,
        )


# ==========================================
# 8. 非文本响应拒绝
# ==========================================

def test_non_text_response():

    model = Mock()

    model.invoke.return_value = AIMessage(
        content=[
            {
                "type": "text",
                "text": "模拟文本块",
            }
        ]
    )

    with pytest.raises(
        ValueError,
        match="返回非文本内容",
    ):

        generate_out_of_scope_answer(
            "Python是什么？",
            model=model,
        )


# ==========================================
# 9. 模型调用异常向上层传播
# ==========================================

def test_model_exception_propagates():

    model = Mock()

    model.invoke.side_effect = RuntimeError(
        "模拟模型服务不可用"
    )

    with pytest.raises(
        RuntimeError,
        match="模拟模型服务不可用",
    ):

        generate_out_of_scope_answer(
            "Python是什么？",
            model=model,
        )

    model.invoke.assert_called_once()
