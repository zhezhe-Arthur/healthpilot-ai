from unittest.mock import Mock

import pytest

from app.intent import resolver
from app.intent import classifier

from app.schemas.intent import (
    IntentType,
    IntentSource,
    IntentResult,
    HealthDomain,
)


# ==========================================
# 1. L1 规则短路测试（5条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected",
    [
        ("你好", IntentType.GREETING),
        ("帮我生成健康计划", IntentType.GENERATE_PLAN),
        ("调整健康计划", IntentType.ADJUST_PLAN),
        ("查看我的健康画像", IntentType.QUERY_PROFILE),
        ("查看我的健康计划", IntentType.QUERY_PLAN),
    ],
)
def test_l1_short_circuit(text, expected, monkeypatch):
    """L1 识别成功后，不允许调用 L2。"""

    # 创建模拟的小模型分类器
    mock_l2 = Mock()

    # 替换 Resolver 中的小模型分类函数
    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    # 调用统一意图识别入口
    result = resolver.resolve_intent(text)

    # 验证识别结果
    assert result.intent == expected
    assert result.source == IntentSource.RULE
    assert result.requires_clarification is False

    # 确认没有调用 L2
    mock_l2.assert_not_called()

    print(
        f"\n用户输入：{text}"
        f"\n识别意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\nL2调用次数：{mock_l2.call_count}"
    )


# ==========================================
# 2. L2 语义识别测试（1条）
# ==========================================

def test_l2_fallback(monkeypatch):
    """L1 无法识别时，应该进入 L2。"""

    # 模拟小模型返回健康咨询意图
    mock_l2 = Mock(
        return_value=IntentResult(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
            source=IntentSource.SMALL_LLM,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    text = "最近总是睡不好"

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.HEALTH_CHAT
    assert result.source == IntentSource.SMALL_LLM
    assert result.domains == [HealthDomain.SLEEP]
    assert result.requires_clarification is False

    # 验证 L2 只被调用一次，且参数正确
    mock_l2.assert_called_once_with(text)


# ==========================================
# 3. 纯否定指令测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "不要生成健康计划。",
        "我不想修改之前的运动计划。",
        "不要记录我的体重。",
    ],
)
def test_negative_only(text, monkeypatch):
    """否定指令不能触发业务执行或模型调用。"""

    # 模拟底层模型调用
    mock_model = Mock()

    # 保留真实的 L1 和前置规则
    # 仅替换底层 HTTP 模型调用
    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        mock_model,
    )

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.RULE
    assert "negative_only" in result.matched_rules
    assert result.requires_clarification is False
    assert result.clarification_question is None

    # 不允许调用真实模型
    mock_model.assert_not_called()

    print(
        f"\n用户输入：{text}"
        f"\n匹配规则：{result.matched_rules}"
        f"\n识别原因：{result.reason}"
    )


# ==========================================
# 4. 上下文缺失测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "那就改成20分钟吧。",
        "还是按照之前那个来吧。",
    ],
)
def test_missing_context(text, monkeypatch):
    """缺少必要上下文时，应返回澄清请求。"""

    mock_model = Mock()

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        mock_model,
    )

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.RULE
    assert "missing_context" in result.matched_rules
    assert result.requires_clarification is True

    # 验证原有澄清问题没有被覆盖
    assert result.clarification_question == (
        "你指的是之前的哪个计划或建议？"
    )

    mock_model.assert_not_called()

    print(
        f"\n用户输入：{text}"
        f"\n需要澄清：{result.requires_clarification}"
        f"\n澄清问题：{result.clarification_question}"
    )


# ==========================================
# 5. 小模型无法识别测试（1条）
# ==========================================

def test_unknown_intent(monkeypatch):
    """小模型无法识别时，生成默认澄清问题。"""

    mock_l2 = Mock(
        return_value=IntentResult(
            intent=IntentType.UNKNOWN,
            source=IntentSource.SMALL_LLM,
            requires_clarification=False,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    text = "帮我处理一下这个事情"

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.SMALL_LLM
    assert result.requires_clarification is True

    assert result.clarification_question == (
        resolver.DEFAULT_CLARIFICATION_QUESTION
    )

    mock_l2.assert_called_once_with(text)


# ==========================================
# 6. 已识别但需要澄清测试（1条）
# ==========================================

def test_known_intent_requires_clarification(monkeypatch):
    """明确业务意图不代表已经满足执行条件。"""

    mock_l2 = Mock(
        return_value=IntentResult(
            intent=IntentType.ADJUST_PLAN,
            source=IntentSource.SMALL_LLM,
            requires_clarification=True,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    text = "之前的安排不合适，帮我改一下"

    result = resolver.resolve_intent(text)

    # 保留原有业务意图
    assert result.intent == IntentType.ADJUST_PLAN

    # 后续 Router 必须优先处理澄清状态
    assert result.requires_clarification is True
    assert result.clarification_question

    mock_l2.assert_called_once_with(text)


# ==========================================
# 7. 模型服务异常测试（1条）
# ==========================================

def test_model_service_failure(monkeypatch):
    """模型服务异常不能被误判为用户表达不清楚。"""

    mock_l2 = Mock(
        return_value=IntentResult(
            intent=IntentType.UNKNOWN,
            source=IntentSource.UNKNOWN,
            reason="小型 LLM 意图识别服务调用失败",
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    text = "最近睡眠不好"

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.UNKNOWN

    # 服务故障不应该要求用户再次描述问题
    assert result.requires_clarification is False
    assert result.clarification_question is None

    assert result.reason == (
        "小型 LLM 意图识别服务调用失败"
    )

    mock_l2.assert_called_once_with(text)


# ==========================================
# 8. 无效输入测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected_reason",
    [
        ("", "用户输入为空"),
        ("   ", "用户输入为空"),
        ("健康" * 7000, "用户输入过长"),
    ],
)
def test_invalid_input(text, expected_reason, monkeypatch):
    """无效输入不能进入 L1 或 L2。"""

    # 分别模拟规则匹配与模型识别
    mock_l1 = Mock()
    mock_l2 = Mock()

    monkeypatch.setattr(
        resolver,
        "match_intent",
        mock_l1,
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.UNKNOWN
    assert result.reason == expected_reason
    assert result.requires_clarification is True
    assert result.clarification_question

    # 无效输入不应进入任何识别阶段
    mock_l1.assert_not_called()
    mock_l2.assert_not_called()


# ==========================================
# 9. 非健康业务测试（1条）
# ==========================================

def test_out_of_scope(monkeypatch):
    """非健康请求应该保留 OUT_OF_SCOPE 分类。"""

    mock_l2 = Mock(
        return_value=IntentResult(
            intent=IntentType.OUT_OF_SCOPE,
            source=IntentSource.SMALL_LLM,
        )
    )

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    text = "帮我编写Java排序算法"

    result = resolver.resolve_intent(text)

    assert result.intent == IntentType.OUT_OF_SCOPE
    assert result.source == IntentSource.SMALL_LLM
    assert result.requires_clarification is False

    mock_l2.assert_called_once_with(text)


# ==========================================
# 10. 原始结果保护测试（1条）
# ==========================================

def test_original_result_not_modified(monkeypatch):
    """Resolver 不应该直接修改原始识别结果。"""

    # 创建原始分类结果
    original = IntentResult(
        intent=IntentType.UNKNOWN,
        source=IntentSource.SMALL_LLM,
        requires_clarification=False,
    )

    mock_l2 = Mock(return_value=original)

    monkeypatch.setattr(
        resolver,
        "classify_with_small_llm",
        mock_l2,
    )

    result = resolver.resolve_intent(
        "帮我处理一下"
    )

    # 新结果包含澄清信息
    assert result.requires_clarification is True
    assert result.clarification_question

    # 原始结果保持不变
    assert original.requires_clarification is False
    assert original.clarification_question is None

    # 确认返回的是新对象
    assert result is not original