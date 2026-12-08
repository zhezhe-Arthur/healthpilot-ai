
from unittest.mock import Mock, patch

import pytest

from langchain_openai import ChatOpenAI
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
)
from langchain_core.outputs import (
    ChatGeneration,
    ChatResult,
)

from app.infrastructure.concurrency import (
    ModelConcurrencyLimiter,
    ModelConcurrencyError,
)

from app.infrastructure import chat_model

from app.guardrails import llm_guard
from app.intent import classifier

from app.schemas.intent import (
    IntentType,
    IntentSource,
)


# ==========================================
# 公共测试限制器
# ==========================================

@pytest.fixture
def limiter():

    return ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )


# ==========================================
# 1. 安全模型过载时不发送 HTTP 请求
# ==========================================

def test_guard_overload(limiter, monkeypatch):

    monkeypatch.setattr(
        llm_guard,
        "local_model_limiter",
        limiter,
    )

    opener = Mock()

    monkeypatch.setattr(
        llm_guard,
        "build_opener",
        Mock(return_value=opener),
    )

    # 占用唯一的模型执行名额
    with limiter.slot():

        with pytest.raises(ModelConcurrencyError):

            llm_guard.check_input(
                "最近睡眠不好"
            )

    # 排队超时后不能发送网络请求
    opener.open.assert_not_called()


# ==========================================
# 2. 安全模型过载不重复重试
# ==========================================

def test_guard_overload_no_retry():

    guard = Mock(
        side_effect=ModelConcurrencyError(
            "模型繁忙"
        )
    )

    result = llm_guard.guarded_call(
        guard,
        "测试消息",
        max_attempts=3,
        retry_delay=0,
    )

    # 安全服务不可用
    assert result is None

    # 即使设置3次尝试，也不重复排队
    guard.assert_called_once()


# ==========================================
# 3. 意图模型过载时不发送 HTTP 请求
# ==========================================

def test_intent_overload(limiter, monkeypatch):

    monkeypatch.setattr(
        classifier,
        "local_model_limiter",
        limiter,
    )

    opener = Mock()

    monkeypatch.setattr(
        classifier,
        "build_opener",
        Mock(return_value=opener),
    )

    with limiter.slot():

        with pytest.raises(ModelConcurrencyError):

            classifier._call_intent_model(
                "Redis是什么？"
            )

    opener.open.assert_not_called()


# ==========================================
# 4. 意图模型过载不重复重试
# ==========================================

def test_intent_overload_no_retry(monkeypatch):

    mock_call = Mock(
        side_effect=ModelConcurrencyError(
            "模型繁忙"
        )
    )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        mock_call,
    )

    result = classifier.classify_with_small_llm(
        "Redis是什么？"
    )

    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.UNKNOWN

    mock_call.assert_called_once()


# ==========================================
# 5. 两个本地模型共享同一个限制器
# ==========================================

def test_shared_local_limiter():

    assert (
        llm_guard.local_model_limiter
        is classifier.local_model_limiter
    )


# ==========================================
# 公共测试模型
# ==========================================

@pytest.fixture
def model():

    return chat_model.LimitedChatOpenAI(
        model="test-model",
        api_key="test-key",
        streaming=False,
        disable_streaming=True,
        max_retries=0,
    )


# ==========================================
# 6. DeepSeek 模型正常执行
# ==========================================

def test_deepseek_success(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    expected = ChatResult(
        generations=[
            ChatGeneration(
                message=AIMessage(
                    content="模拟模型回答"
                )
            )
        ]
    )

    # Mock 父类生成方法
    # 不发送真实 DeepSeek 请求
    with patch.object(
        ChatOpenAI,
        "_generate",
        return_value=expected,
    ) as generate:

        response = model.invoke([
            HumanMessage(content="测试消息")
        ])

        generate.assert_called_once()

    assert response.content == "模拟模型回答"


# ==========================================
# 7. DeepSeek 过载时不执行父类生成
# ==========================================

def test_deepseek_overload(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
    ) as generate:

        # 模拟所有执行名额已经占用
        with limiter.slot():

            with pytest.raises(
                ModelConcurrencyError
            ):

                model.invoke([
                    HumanMessage(content="测试消息")
                ])

        generate.assert_not_called()


# ==========================================
# 8. DeepSeek 异常时释放执行名额
# ==========================================

def test_deepseek_release_after_error(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
        side_effect=RuntimeError(
            "模拟模型调用失败"
        ),
    ):

        with pytest.raises(RuntimeError):

            model.invoke([
                HumanMessage(content="测试消息")
            ])

    # 模型失败后，仍然能够获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 9. bind() 后仍然保留并发保护
# ==========================================

def test_bound_model_keeps_limiter(
    model,
    limiter,
    monkeypatch,
):

    monkeypatch.setattr(
        chat_model,
        "deepseek_limiter",
        limiter,
    )

    # 模拟 Runtime 中的 general_model
    bound_model = model.bind(
        max_tokens=512
    )

    with patch.object(
        ChatOpenAI,
        "_generate",
    ) as generate:

        with limiter.slot():

            with pytest.raises(
                ModelConcurrencyError
            ):

                bound_model.invoke([
                    HumanMessage(
                        content="Redis是什么？"
                    )
                ])

        generate.assert_not_called()
