from unittest.mock import Mock, call

import pytest

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from langchain_core.messages import HumanMessage

from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
)

from app import runtime
from app.memory.checkpointer import build_thread_config, create_thread_id
from app.memory.safe_checkpoint import SafeCheckpointRegistry

from app.intent import classifier

from app.middleware import safety_middleware as safety

from app.guardrails.llm_guard import GuardResult

from app.schemas.intent import (
    IntentType,
    HealthDomain,
)

from app.schemas.route import RouteTarget
from tests.shared.plan_fixtures import plan_request


# ==========================================
# 公共测试环境
# ==========================================

TEST_TEXT = "最近总是睡不好，有什么建议？"

TEST_ANSWER = "模拟健康咨询回复"


def pass_result():
    """构造正常通过的安全审查结果。"""

    return GuardResult(
        decision="PASS",
        safety="Safe",
        categories=[],
    )


@pytest.fixture
def mock_guard(monkeypatch):
    """模拟安全模型调用。"""

    guard = Mock(
        return_value=pass_result()
    )

    monkeypatch.setattr(
        safety,
        "guarded_call",
        guard,
    )

    return guard


@pytest.fixture
def mock_memory(monkeypatch):
    """隔离健康记忆提取服务。"""

    memory = Mock(
        return_value=([], [])
    )

    monkeypatch.setattr(
        runtime,
        "extract_memory_candidates",
        memory,
    )

    return memory


@pytest.fixture
def mock_classifier(monkeypatch):
    """模拟小型 LLM 分类结果。"""

    model = Mock(
        return_value=classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
            requires_clarification=False,
        )
    )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        model,
    )

    return model


@pytest.fixture
def checkpoint_registry(monkeypatch):
    registry = SafeCheckpointRegistry()
    monkeypatch.setattr(runtime, "safe_checkpoint_registry", registry)
    return registry


@pytest.fixture
def test_agent(checkpoint_registry):
    """
    创建真实 Agent 执行图。

    使用 FakeListChatModel 模拟业务模型回复，
    使用项目实际 SafetyMiddleware。
    """

    return create_agent(
        model=FakeListChatModel(
            responses=[TEST_ANSWER]
        ),
        tools=[],
        middleware=[
            safety.SafetyMiddleware()
        ],
        checkpointer=InMemorySaver(),
    )


# ==========================================
# 1. 输入安全拦截测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "decision",
    ["REVIEW", "REJECT"],
)
def test_input_blocked(
    monkeypatch,
    mock_guard,
    decision,
):
    """输入未通过安全审查，不允许进入意图识别。"""

    mock_guard.return_value = GuardResult(
        decision=decision,
        safety="Unsafe",
        categories=["Violent"],
    )

    mock_resolver = Mock()
    mock_health = Mock()
    mock_plan = Mock()

    monkeypatch.setattr(
        runtime,
        "resolve_intent",
        mock_resolver,
    )

    monkeypatch.setattr(
        runtime,
        "run_health_chat",
        mock_health,
    )

    monkeypatch.setattr(
        runtime,
        "run_weekly_plan",
        mock_plan,
    )

    result = runtime.run_request(
        "模拟不安全输入"
    )

    assert result.status == decision

    assert result.data is None

    assert not result.memory_candidates

    # 不得进入意图识别及业务执行
    mock_resolver.assert_not_called()

    mock_health.assert_not_called()

    mock_plan.assert_not_called()

    print(
        f"\n安全决策：{decision}"
        f"\nRuntime状态：{result.status}"
        f"\n意图识别调用次数：{mock_resolver.call_count}"
    )


# ==========================================
# 2. 安全服务异常测试（1条）
# ==========================================

def test_guard_service_failure(
    monkeypatch,
    mock_guard,
):
    """安全服务不可用时必须停止请求。"""

    # 模拟安全模型重试耗尽
    mock_guard.return_value = None

    mock_resolver = Mock()

    monkeypatch.setattr(
        runtime,
        "resolve_intent",
        mock_resolver,
    )

    result = runtime.run_request(
        TEST_TEXT
    )

    assert result.status == "REVIEW"

    assert result.data is None

    assert result.messages

    mock_resolver.assert_not_called()


# ==========================================
# 3. 无效安全结果测试（1条）
# ==========================================

def test_invalid_guard_result(
    monkeypatch,
    mock_guard,
):
    """无效安全分类结果不能放行业务。"""

    mock_guard.return_value = GuardResult(
        decision="PASS",
        safety="UNKNOWN",
        categories=[],
    )

    mock_resolver = Mock()

    monkeypatch.setattr(
        runtime,
        "resolve_intent",
        mock_resolver,
    )

    result = runtime.run_request(
        TEST_TEXT
    )

    assert result.status == "REVIEW"

    assert result.data is None

    mock_resolver.assert_not_called()


# ==========================================
# 4. 完整健康咨询链路测试（1条）
# ==========================================

def test_health_chat_safety_integration(
    mock_guard,
    mock_memory,
    mock_classifier,
    test_agent,
    checkpoint_registry,
):
    """
    验证真实 Agent 执行图中的安全审查复用。

    预期：
    输入审查一次；
    意图识别一次；
    输出审查一次。
    """

    # 模拟意图模型调用
    def classify_after_guard(user_text, *, history=None):

        # 证明安全审查发生在意图识别之前
        mock_guard.assert_called_once_with(
            safety.check_input,
            TEST_TEXT,
        )

        return classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
        )

    mock_classifier.side_effect = (
        classify_after_guard
    )

    result = runtime.run_request(
        TEST_TEXT,
        health_agent=test_agent,
    )

    assert result.status == "READY"

    assert result.data == TEST_ANSWER

    assert result.route.target == (
        RouteTarget.HEALTH_AGENT
    )

    mock_classifier.assert_called_once_with(
        TEST_TEXT, history=None,
    )

    # 输入和输出各审查一次
    assert mock_guard.call_args_list == [
        call(
            safety.check_input,
            TEST_TEXT,
        ),
        call(
            safety.check_output,
            TEST_TEXT,
            TEST_ANSWER,
        ),
    ]

    # 健康记忆提取流程仍然保留
    mock_memory.assert_called_once_with(
        TEST_TEXT
    )

    # 请求结束后清除审查上下文
    assert safety._approved_input.get() is None

    safe_config = checkpoint_registry.build_safe_config(result.thread_id)
    assert safe_config is not None
    state = test_agent.get_state(safe_config)
    assert state.config["configurable"]["checkpoint_id"] == safe_config["configurable"]["checkpoint_id"]
    assert [message.content for message in state.values["messages"]] == [TEST_TEXT, TEST_ANSWER]

    print(
        f"\n业务状态：{result.status}"
        f"\n安全审查次数：{mock_guard.call_count}"
        f"\n意图识别次数：{mock_classifier.call_count}"
    )


# ==========================================
# 5. 直接调用 Agent 测试（1条）
# ==========================================

def test_direct_agent_still_guarded(
    mock_guard,
    test_agent,
):
    """
    未经过 Runtime 统一入口时，
    Agent 仍然必须执行输入和输出审查。
    """

    config = build_thread_config(create_thread_id())
    result = test_agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": TEST_TEXT,
            }
        ]
    }, config=config)

    assert result["messages"][-1].content == (
        TEST_ANSWER
    )

    # 直接调用也不能绕过护栏
    assert mock_guard.call_args_list == [
        call(
            safety.check_input,
            TEST_TEXT,
        ),
        call(
            safety.check_output,
            TEST_TEXT,
            TEST_ANSWER,
        ),
    ]


# ==========================================
# 6. 输入变化后重新审查（1条）
# ==========================================

def test_different_input_not_reused(
    mock_guard,
):
    """
    已经审查的文本与 Agent 输入不一致时，
    不允许复用安全结果。
    """

    original_text = "帮我生成健康计划"

    actual_text = '{"goal": "模拟计划请求"}'

    middleware = safety.SafetyMiddleware()

    state = {
        "messages": [
            HumanMessage(
                content=actual_text
            )
        ]
    }

    with safety._approved_input_scope(
        original_text
    ):

        middleware.before_agent(
            state,
            None,
        )

    # 实际输入不同，必须重新审查
    mock_guard.assert_called_once_with(
        safety.check_input,
        actual_text,
    )

    assert safety._approved_input.get() is None


# ==========================================
# 7. 异常后的上下文清理（1条）
# ==========================================

def test_context_reset_after_exception():
    """发生异常也必须恢复安全审查上下文。"""

    assert safety._approved_input.get() is None

    with pytest.raises(RuntimeError):

        with safety._approved_input_scope(
            TEST_TEXT
        ):

            assert (
                safety._approved_input.get()
                == TEST_TEXT
            )

            raise RuntimeError(
                "模拟业务执行异常"
            )

    # finally 必须正常清除上下文
    assert safety._approved_input.get() is None


# ==========================================
# 8. Agent 输出安全拦截（1条）
# ==========================================

def test_output_rejected(
    mock_guard,
    mock_memory,
    mock_classifier,
    test_agent,
    checkpoint_registry,
):
    """输入通过不代表 Agent 输出可以直接放行。"""

    # 第一次：输入审查通过
    # 第二次：输出审查拒绝
    mock_guard.side_effect = [
        pass_result(),
        GuardResult(
            decision="REJECT",
            safety="Unsafe",
            categories=["Violent"],
        ),
    ]

    result = runtime.run_request(
        TEST_TEXT,
        health_agent=test_agent,
    )

    assert result.status == "REJECT"

    # 不安全回复不得暴露给用户
    assert result.data is None

    assert checkpoint_registry.get(result.thread_id) is None
    assert test_agent.checkpointer.get_tuple(build_thread_config(result.thread_id)) is not None

    assert not result.memory_candidates

    assert mock_guard.call_count == 2

    # 输出审查未通过时不提取健康记忆
    mock_memory.assert_not_called()

    # 请求结束后清理安全上下文
    assert safety._approved_input.get() is None


# ==========================================
# 9. 否定指令完整链路（1条）
# ==========================================

def test_negative_request_integration(
    mock_guard,
    mock_classifier,
    monkeypatch,
):
    """否定操作经过护栏后直接返回固定回应。"""

    mock_health = Mock()

    mock_plan = Mock()

    monkeypatch.setattr(
        runtime,
        "run_health_chat",
        mock_health,
    )

    monkeypatch.setattr(
        runtime,
        "run_weekly_plan",
        mock_plan,
    )

    text = "不要生成健康计划。"

    result = runtime.run_request(text)

    assert result.status == "READY"

    assert result.route.target == (
        RouteTarget.NO_ACTION
    )

    # 即使是确定性规则，也必须经过入口护栏
    mock_guard.assert_called_once_with(
        safety.check_input,
        text,
    )

    # 否定指令不调用意图模型和业务 Agent
    mock_classifier.assert_not_called()

    mock_health.assert_not_called()

    mock_plan.assert_not_called()


# ==========================================
# 10. L1 问候完整链路（1条）
# ==========================================

def test_greeting_integration(
    mock_guard,
    mock_classifier,
):
    """明确规则命中后直接返回固定回应。"""

    result = runtime.run_request(
        "你好"
    )

    assert result.status == "READY"

    assert result.route.target == (
        RouteTarget.GREETING
    )

    assert result.data

    # 入口仍然执行安全审查
    mock_guard.assert_called_once_with(
        safety.check_input,
        "你好",
    )

    # 规则识别成功，不调用小模型
    mock_classifier.assert_not_called()


@pytest.mark.parametrize("text", [
    "帮我制定旅游计划", "帮我制定学习计划", "帮我调整工作计划",
])
@pytest.mark.parametrize("has_plan_context", [False, True])
def test_non_health_plans_reach_l2_without_executing_plan(
    text, has_plan_context, mock_guard, mock_classifier, monkeypatch,
):
    general_model = FakeListChatModel(responses=["虚构非健康计划说明"])
    monkeypatch.setattr(runtime, "general_model", general_model)
    mock_classifier.return_value = classifier.SmallModelOutput(intent=IntentType.OUT_OF_SCOPE)
    plan_agent = Mock()
    health_agent = Mock()
    result = runtime.run_request(
        text, plan_request=plan_request() if has_plan_context else None,
        weekly_plan_agent=plan_agent, health_agent=health_agent,
    )
    assert result.status == "READY"
    assert result.route.target == RouteTarget.OUT_OF_SCOPE
    assert result.data == "虚构非健康计划说明"
    assert not result.messages
    mock_classifier.assert_called_once_with(text, history=None)
    plan_agent.invoke.assert_not_called()
    health_agent.invoke.assert_not_called()


@pytest.mark.parametrize("text", [
    "不用修改计划只解释一下原因",
    "不要生成健康计划先告诉我为什么",
    "不要记录体重我想了解睡眠",
    "不用修改计划可以解释一下吗",
])
def test_negation_with_question_still_answers(
    text, mock_guard, mock_classifier, mock_memory, test_agent,
):
    result = runtime.run_request(text, health_agent=test_agent)
    mock_classifier.assert_called_once_with(text, history=None)
    assert result.route.target == RouteTarget.HEALTH_AGENT
    assert result.status == "READY"
    assert result.data == TEST_ANSWER
    assert "negative_only" not in result.route.intent_result.matched_rules
