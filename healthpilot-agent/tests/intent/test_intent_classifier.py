import time

import pytest

# 导入分类器模块，方便使用 monkeypatch 替换内部函数
from app.intent import classifier

# 导入意图识别相关数据结构
from app.schemas.intent import (
    IntentType,
    IntentSource,
    HealthDomain,
)


# ==========================================
# 1. 小模型真实业务意图测试（10条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected, expected_domains",
    [
        (
            "最近总是睡不好，有什么改善方法？",
            IntentType.HEALTH_CHAT,
            {HealthDomain.SLEEP},
        ),
        (
            "每天跑步半小时对身体好吗？",
            IntentType.HEALTH_CHAT,
            {HealthDomain.EXERCISE},
        ),
        (
            "晚上吃太多东西是不是容易长胖？",
            IntentType.HEALTH_CHAT,
            {HealthDomain.NUTRITION},
        ),
        (
            "帮我安排一下未来七天该怎么吃、怎么运动。",
            IntentType.GENERATE_PLAN,
            {
                HealthDomain.NUTRITION,
                HealthDomain.EXERCISE,
            },
        ),
        (
            "之前的运动计划太累了，帮我调整一下。",
            IntentType.ADJUST_PLAN,
            {HealthDomain.EXERCISE},
        ),
        (
            "我想看看这周都安排了哪些健康任务。",
            IntentType.QUERY_PLAN,
            set(),
        ),
        (
            "系统现在记录了我的哪些个人健康资料？",
            IntentType.QUERY_PROFILE,
            set(),
        ),
        (
            "帮我记录一下，我现在的体重是75公斤。",
            IntentType.UPDATE_HEALTH_INFO,
            set(),
        ),
        (
            "帮我总结一下上周健康计划完成得怎么样。",
            IntentType.WEEKLY_REVIEW,
            set(),
        ),
        (
            "帮我编写一个Java排序算法。",
            IntentType.OUT_OF_SCOPE,
            set(),
        ),
    ],
)
@pytest.mark.live
def test_small_llm_intent(
    text,
    expected,
    expected_domains,
):
    """验证真实小模型的意图分类能力。"""

    # 记录开始时间
    start = time.perf_counter()

    # 执行小模型分类
    result = classifier.classify_with_small_llm(
        text
    )

    # 计算识别耗时
    elapsed = time.perf_counter() - start

    # 先打印结果，再执行断言
    # 即使测试失败，也能看到完整分类结果
    print(
        f"\n用户输入：{text}"
        f"\n预期意图：{expected.value}"
        f"\n实际意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\n健康领域：{[d.value for d in result.domains]}"
        f"\n需要澄清：{result.requires_clarification}"
        f"\n识别耗时：{elapsed:.3f}s"
        f"\n识别原因：{result.reason}"
    )

    # 验证识别结果
    assert result.intent == expected

    # 验证确实使用了小模型
    assert result.source == IntentSource.SMALL_LLM

    # 验证明确要求识别出的健康领域
    assert expected_domains.issubset(
        set(result.domains)
    )

    # 明确业务意图不需要澄清
    assert result.requires_clarification is False

    # 非健康请求不应包含健康领域
    if expected == IntentType.OUT_OF_SCOPE:
        assert not result.domains


# ==========================================
# 2. 纯否定指令测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "不要生成健康计划。",
        "我不想修改之前的运动计划。",
        "不要记录我的体重。",
        "不用修改计划",
        "别再调整本周健康计划了",
    ],
)
def test_negative_intent(text, monkeypatch):
    """验证纯否定指令由规则直接处理。"""

    # 记录模型调用次数
    call_count = 0

    def forbidden_model_call(*args, **kwargs):
        nonlocal call_count

        call_count += 1

        raise RuntimeError(
            "否定指令不应该调用小模型"
        )

    # 替换真实模型调用函数
    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        forbidden_model_call,
    )

    # 避免错误调用时产生重试等待
    monkeypatch.setattr(
        classifier,
        "INTENT_RETRY_DELAY",
        0,
    )

    # 执行意图识别
    result = classifier.classify_with_small_llm(
        text
    )

    print(
        f"\n用户输入：{text}"
        f"\n识别意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\n匹配规则：{result.matched_rules}"
        f"\n模型调用次数：{call_count}"
        f"\n识别原因：{result.reason}"
    )

    # 否定指令不能执行对应业务
    assert result.intent == IntentType.UNKNOWN

    # 必须由规则识别
    assert result.source == IntentSource.RULE

    # 验证匹配了否定规则
    assert "negative_only" in result.matched_rules

    # 用户已经明确拒绝，不需要再次确认
    assert result.requires_clarification is False

    # 验证完全没有调用小模型
    assert call_count == 0


# ==========================================
# 3. 上下文缺失测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "那就改成20分钟吧。",
        "还是按照之前那个来吧。",
    ],
)
def test_context_required(text, monkeypatch):
    """验证缺少上下文时返回澄清请求。"""

    call_count = 0

    def forbidden_model_call(*args, **kwargs):
        nonlocal call_count

        call_count += 1

        raise RuntimeError(
            "明确缺少上下文时不应该调用小模型"
        )

    # 禁止调用真实模型
    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        forbidden_model_call,
    )

    monkeypatch.setattr(
        classifier,
        "INTENT_RETRY_DELAY",
        0,
    )

    result = classifier.classify_with_small_llm(
        text
    )

    print(
        f"\n用户输入：{text}"
        f"\n识别意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\n匹配规则：{result.matched_rules}"
        f"\n需要澄清：{result.requires_clarification}"
        f"\n澄清问题：{result.clarification_question}"
        f"\n模型调用次数：{call_count}"
    )

    # 缺少历史信息，不能直接执行业务
    assert result.intent == IntentType.UNKNOWN

    # 必须由规则识别
    assert result.source == IntentSource.RULE

    # 验证上下文缺失规则
    assert "missing_context" in result.matched_rules

    # 必须要求用户补充上下文
    assert result.requires_clarification is True

    # 必须提供澄清问题
    assert result.clarification_question

    # 不允许调用模型猜测历史上下文
    assert call_count == 0


# ==========================================
# 4. 直接测试前置规则（5条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected_rule",
    [
        ("不要生成健康计划。", "negative_only"),
        ("我不想修改之前的运动计划。", "negative_only"),
        ("不要记录我的体重。", "negative_only"),
        ("那就改成20分钟吧。", "missing_context"),
        ("还是按照之前那个来吧。", "missing_context"),
    ],
)
def test_precheck_rules(text, expected_rule):
    """单独验证前置规则函数，不经过分类器入口。"""

    # 直接调用内部前置校验函数
    result = classifier._precheck_intent(text)

    print(
        f"\n用户输入：{text}"
        f"\n预期规则：{expected_rule}"
        f"\n实际结果：{result}"
    )

    # 确保规则成功匹配
    assert result is not None

    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.RULE

    assert expected_rule in result.matched_rules


# ==========================================
# 5. 前置规则反例测试（4条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "最近睡眠质量不太好，有什么建议？",
        "不要生成健康计划，但可以给我一些运动建议。",
        "不要记录体重，同时帮我制定运动计划。",
        "我不想修改之前的运动计划，想了解运动损伤。",
        "不用修改计划只解释一下原因",
        "不要生成健康计划先告诉我为什么",
        "不要记录体重我想了解睡眠",
        "不用修改计划可以解释一下吗",
        "不要生成这个东西",
        "不用修改计划？",
    ],
)
def test_precheck_should_not_block(text):
    """正常咨询或复合意图不能被简单规则拦截。"""

    result = classifier._precheck_intent(text)

    print(
        f"\n用户输入：{text}"
        f"\n前置规则结果：{result}"
    )

    # 返回 None 表示允许继续进行语义识别
    assert result is None


# ==========================================
# 6. 多健康领域测试（1条）
# ==========================================

@pytest.mark.live
def test_multiple_domains():
    """验证真实小模型支持多个健康领域。"""

    result = classifier.classify_with_small_llm(
        "我想改善睡眠质量，同时增加日常运动，"
        "有什么建议吗？"
    )

    print(
        f"\n识别意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\n健康领域：{[d.value for d in result.domains]}"
    )

    assert result.source == IntentSource.SMALL_LLM

    assert result.intent == IntentType.HEALTH_CHAT

    assert HealthDomain.SLEEP in result.domains

    assert HealthDomain.EXERCISE in result.domains


# ==========================================
# 7. 无效输入测试（3条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected_reason",
    [
        ("", "用户输入为空"),
        ("   ", "用户输入为空"),
        ("健康" * 7000, "用户输入过长"),
    ],
)
def test_invalid_input(
    text,
    expected_reason,
    monkeypatch,
):
    """无效输入不允许调用模型。"""

    call_count = 0

    def forbidden_model_call(*args, **kwargs):
        nonlocal call_count

        call_count += 1

        raise RuntimeError(
            "无效输入不应该调用小模型"
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        forbidden_model_call,
    )

    monkeypatch.setattr(
        classifier,
        "INTENT_RETRY_DELAY",
        0,
    )

    result = classifier.classify_with_small_llm(
        text
    )

    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.UNKNOWN

    assert result.reason == expected_reason

    assert call_count == 0

    print(
        f"\n识别原因：{result.reason}"
        f"\n模型调用次数：{call_count}"
    )


# ==========================================
# 8. 模型调用成功测试（1条）
# ==========================================

def test_mock_model_success(monkeypatch):
    """不调用真实模型，验证结果转换逻辑。"""

    call_count = 0

    def fake_model_call(user_text, *, history=None):
        nonlocal call_count

        call_count += 1

        # 模拟小模型结构化返回
        return classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
            requires_clarification=False,
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_call,
    )

    result = classifier.classify_with_small_llm(
        "最近总是失眠，有什么建议？"
    )

    assert result.intent == IntentType.HEALTH_CHAT

    assert result.source == IntentSource.SMALL_LLM

    assert result.domains == [HealthDomain.SLEEP]

    assert call_count == 1


# ==========================================
# 9. 模型调用失败测试（1条）
# ==========================================

def test_model_failure(monkeypatch):
    """验证模型服务异常时有限重试并降级。"""

    call_count = 0

    def fake_model_failure(user_text, *, history=None):
        nonlocal call_count

        call_count += 1

        # 模拟模型服务连接失败
        raise ConnectionError(
            "模拟模型服务不可用"
        )

    # 模拟模型调用失败
    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_failure,
    )

    # 固定测试环境中的最大尝试次数
    monkeypatch.setattr(
        classifier,
        "INTENT_MAX_ATTEMPTS",
        2,
    )

    # 测试无需实际等待
    monkeypatch.setattr(
        classifier,
        "INTENT_RETRY_DELAY",
        0,
    )

    result = classifier.classify_with_small_llm(
        "最近总是睡不好"
    )

    print(
        f"\n调用次数：{call_count}"
        f"\n识别意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
        f"\n失败原因：{result.reason}"
    )

    # 必须执行两次尝试
    assert call_count == 2

    # 全部失败后降级为 UNKNOWN
    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.UNKNOWN

    assert result.reason == (
        "小型 LLM 意图识别服务调用失败"
    )


# ==========================================
# 10. 重试成功测试（1条）
# ==========================================

def test_model_retry_success(monkeypatch):
    """验证首次调用失败、第二次调用成功。"""

    call_count = 0

    def fake_model_call(user_text, *, history=None):
        nonlocal call_count

        call_count += 1

        # 第一次调用模拟网络超时
        if call_count == 1:
            raise TimeoutError(
                "模拟模型请求超时"
            )

        # 第二次调用成功
        return classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
            requires_clarification=False,
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_call,
    )

    monkeypatch.setattr(
        classifier,
        "INTENT_MAX_ATTEMPTS",
        2,
    )

    monkeypatch.setattr(
        classifier,
        "INTENT_RETRY_DELAY",
        0,
    )

    result = classifier.classify_with_small_llm(
        "最近总是睡不好"
    )

    assert call_count == 2

    assert result.intent == IntentType.HEALTH_CHAT

    assert result.source == IntentSource.SMALL_LLM

    print(f"\n第 {call_count} 次调用成功")


# ==========================================
# 11. 正常 UNKNOWN 不重试测试（1条）
# ==========================================

def test_unknown_no_retry(monkeypatch):
    """模型正常返回 UNKNOWN 不属于服务异常。"""

    call_count = 0

    def fake_model_call(user_text, *, history=None):
        nonlocal call_count

        call_count += 1

        return classifier.SmallModelOutput(
            intent=IntentType.UNKNOWN,
            domains=[],
            requires_clarification=True,
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_call,
    )

    monkeypatch.setattr(
        classifier,
        "INTENT_MAX_ATTEMPTS",
        2,
    )

    result = classifier.classify_with_small_llm(
        "帮我处理一下这个事情"
    )

    assert result.intent == IntentType.UNKNOWN

    assert result.source == IntentSource.SMALL_LLM

    assert result.requires_clarification is True

    # 正常分类结果不需要重试
    assert call_count == 1


# ==========================================
# 12. 模型输出格式校验（3条）
# ==========================================

@pytest.mark.parametrize(
    "raw_output",
    [
        # 非法 JSON
        "这不是JSON",

        # 不存在的业务意图
        '{"intent": "INVALID_INTENT", "domains": []}',

        # 包含未定义的额外字段
        '{"intent": "HEALTH_CHAT", "domains": [], "admin": true}',
    ],
)
def test_invalid_model_output(raw_output):
    """验证非法模型输出无法通过 Pydantic 校验。"""

    from pydantic import ValidationError

    # 预期抛出数据校验异常
    with pytest.raises(ValidationError):

        classifier.SmallModelOutput.model_validate_json(
            raw_output
        )


# ==========================================
# 13. 健康领域去重测试（1条）
# ==========================================

def test_domain_deduplication(monkeypatch):
    """验证模型返回的重复健康领域会被去重。"""

    def fake_model_call(user_text, *, history=None):

        return classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[
                HealthDomain.SLEEP,
                HealthDomain.SLEEP,
                HealthDomain.EXERCISE,
            ],
            requires_clarification=False,
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_call,
    )

    result = classifier.classify_with_small_llm(
        "如何改善睡眠和运动习惯？"
    )

    assert result.domains == [
        HealthDomain.SLEEP,
        HealthDomain.EXERCISE,
    ]


# ==========================================
# 14. 结构化结果测试（1条）
# ==========================================

def test_serialization(monkeypatch):
    """验证统一 IntentResult 的序列化能力。"""

    def fake_model_call(user_text, *, history=None):

        return classifier.SmallModelOutput(
            intent=IntentType.HEALTH_CHAT,
            domains=[HealthDomain.SLEEP],
            requires_clarification=False,
        )

    monkeypatch.setattr(
        classifier,
        "_call_intent_model",
        fake_model_call,
    )

    result = classifier.classify_with_small_llm(
        "最近睡眠质量不太好，有什么建议？"
    )

    # 转换为 JSON 兼容字典
    data = result.model_dump(mode="json")

    print(f"\n结构化结果：{data}")

    assert data["intent"] == "HEALTH_CHAT"

    assert data["source"] == "SMALL_LLM"

    assert data["domains"] == ["SLEEP"]

    assert data["matched_rules"] == []

    assert data["requires_clarification"] is False

    assert data["clarification_question"] is None
