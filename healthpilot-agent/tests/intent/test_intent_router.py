import pytest

from app.intent.router import (
    route_intent,
    GREETING_MESSAGE,
    OUT_OF_SCOPE_MESSAGE,
    NO_ACTION_MESSAGE,
    SERVICE_ERROR_MESSAGE,
)

from app.intent.resolver import (
    DEFAULT_CLARIFICATION_QUESTION,
)

from app.schemas.intent import (
    IntentType,
    IntentSource,
    IntentResult,
    HealthDomain,
)

from app.schemas.route import (
    RouteTarget,
    RouteResult,
)


# ==========================================
# 1. 普通业务路由测试（7条）
# ==========================================

@pytest.mark.parametrize(
    "intent, expected_target",
    [
        (
            IntentType.HEALTH_CHAT,
            RouteTarget.HEALTH_AGENT,
        ),
        (
            IntentType.GENERATE_PLAN,
            RouteTarget.GENERATE_PLAN,
        ),
        (
            IntentType.ADJUST_PLAN,
            RouteTarget.ADJUST_PLAN,
        ),
        (
            IntentType.QUERY_PLAN,
            RouteTarget.QUERY_PLAN,
        ),
        (
            IntentType.QUERY_PROFILE,
            RouteTarget.QUERY_PROFILE,
        ),
        (
            IntentType.UPDATE_HEALTH_INFO,
            RouteTarget.UPDATE_HEALTH_INFO,
        ),
        (
            IntentType.WEEKLY_REVIEW,
            RouteTarget.WEEKLY_REVIEW,
        ),
    ],
)
def test_business_route(intent, expected_target):
    """验证普通业务意图正确映射路由目标。"""

    # 构造已经识别出的业务意图
    intent_result = IntentResult(
        intent=intent,
        source=IntentSource.RULE,
    )

    # 执行业务路由
    result = route_intent(intent_result)

    # 验证路由目标
    assert result.target == expected_target

    # 普通业务由 Runtime 执行
    # Router 不生成固定回复
    assert result.message is None

    # 原始意图信息必须保留
    assert result.intent_result == intent_result

    print(
        f"\n业务意图：{intent.value}"
        f"\n路由目标：{result.target.value}"
        f"\n路由原因：{result.reason}"
    )


# ==========================================
# 2. 固定回应测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "intent, expected_target, expected_message",
    [
        (
            IntentType.GREETING,
            RouteTarget.GREETING,
            GREETING_MESSAGE,
        ),
        (
            IntentType.OUT_OF_SCOPE,
            RouteTarget.OUT_OF_SCOPE,
            OUT_OF_SCOPE_MESSAGE,
        ),
    ],
)
def test_fixed_response(
    intent,
    expected_target,
    expected_message,
):
    """验证固定回应的路由及内容。"""

    result = route_intent(
        IntentResult(
            intent=intent,
            source=IntentSource.SMALL_LLM,
        )
    )

    assert result.target == expected_target

    assert result.message == expected_message

    print(
        f"\n路由目标：{result.target.value}"
        f"\n固定回复：{result.message}"
    )


# ==========================================
# 3. 澄清优先级测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "intent",
    [
        IntentType.HEALTH_CHAT,
        IntentType.GENERATE_PLAN,
        IntentType.ADJUST_PLAN,
    ],
)
def test_clarification_priority(intent):
    """需要澄清时不能进入业务执行路由。"""

    intent_result = IntentResult(
        intent=intent,
        source=IntentSource.SMALL_LLM,
        requires_clarification=True,
        clarification_question="请补充必要信息。",
    )

    result = route_intent(intent_result)

    # 澄清优先于普通业务路由
    assert result.target == (
        RouteTarget.CLARIFICATION
    )

    # 保留原始澄清问题
    assert result.message == "请补充必要信息。"

    print(
        f"\n原始意图：{intent.value}"
        f"\n路由目标：{result.target.value}"
        f"\n澄清问题：{result.message}"
    )


# ==========================================
# 4. 缺少上下文测试（1条）
# ==========================================

def test_missing_context():
    """验证缺少上下文时保留澄清问题。"""

    question = "你指的是之前的哪个计划或建议？"

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.RULE,
        matched_rules=["missing_context"],
        requires_clarification=True,
        clarification_question=question,
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.CLARIFICATION

    assert result.message == question


# ==========================================
# 5. 默认澄清问题测试（1条）
# ==========================================

def test_default_clarification():
    """没有具体澄清问题时使用默认问题。"""

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.SMALL_LLM,
        requires_clarification=True,
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.CLARIFICATION

    assert result.message == (
        DEFAULT_CLARIFICATION_QUESTION
    )


# ==========================================
# 6. 纯否定指令测试（1条）
# ==========================================

def test_negative_only():
    """否定指令不触发业务操作。"""

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.RULE,
        matched_rules=["negative_only"],
        requires_clarification=False,
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.NO_ACTION

    assert result.message == NO_ACTION_MESSAGE

    print(f"\n否定指令回复：{result.message}")


# ==========================================
# 7. 模型服务异常测试（1条）
# ==========================================

def test_service_error():
    """模型服务异常时返回独立错误路由。"""

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.UNKNOWN,
        reason="小型 LLM 意图识别服务调用失败",
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.SERVICE_ERROR

    assert result.message == SERVICE_ERROR_MESSAGE


# ==========================================
# 8. 无效输入路由测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "reason, question",
    [
        (
            "用户输入为空",
            "请输入你想咨询的健康问题。",
        ),
        (
            "用户输入过长",
            "请适当缩短输入内容后重新发送。",
        ),
    ],
)
def test_invalid_input_route(reason, question):
    """无效输入不能被误判为模型服务异常。"""

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.UNKNOWN,
        requires_clarification=True,
        clarification_question=question,
        reason=reason,
    )

    result = route_intent(intent_result)

    # 尽管来源是 UNKNOWN
    # 仍应该优先执行澄清处理
    assert result.target == RouteTarget.CLARIFICATION

    assert result.message == question


# ==========================================
# 9. UNKNOWN 兜底测试（1条）
# ==========================================

def test_unknown_fallback():
    """未知意图不能直接执行业务。"""

    intent_result = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.SMALL_LLM,
        requires_clarification=False,
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.CLARIFICATION

    assert result.message == (
        DEFAULT_CLARIFICATION_QUESTION
    )


# ==========================================
# 10. 原始意图信息保留测试（1条）
# ==========================================

def test_preserve_intent_result():
    """路由时不能丢失健康领域等识别信息。"""

    intent_result = IntentResult(
        intent=IntentType.HEALTH_CHAT,
        source=IntentSource.SMALL_LLM,
        domains=[
            HealthDomain.SLEEP,
            HealthDomain.EXERCISE,
        ],
        reason="小型 LLM 语义识别",
    )

    result = route_intent(intent_result)

    assert result.target == RouteTarget.HEALTH_AGENT

    assert result.intent_result.domains == [
        HealthDomain.SLEEP,
        HealthDomain.EXERCISE,
    ]

    assert result.intent_result.source == (
        IntentSource.SMALL_LLM
    )

    assert result.intent_result.reason == (
        "小型 LLM 语义识别"
    )


# ==========================================
# 11. 结构化结果测试（1条）
# ==========================================

def test_route_serialization():
    """验证路由结果支持 JSON 序列化。"""

    intent_result = IntentResult(
        intent=IntentType.GENERATE_PLAN,
        source=IntentSource.RULE,
        domains=[HealthDomain.EXERCISE],
    )

    result = route_intent(intent_result)

    # 验证返回类型
    assert isinstance(result, RouteResult)

    # 转换为 JSON 兼容字典
    data = result.model_dump(mode="json")

    assert data["target"] == "GENERATE_PLAN"

    assert data["intent_result"]["intent"] == (
        "GENERATE_PLAN"
    )

    assert data["intent_result"]["source"] == "RULE"

    assert data["intent_result"]["domains"] == [
        "EXERCISE"
    ]

    assert data["message"] is None

    print(f"\n结构化路由结果：{data}")