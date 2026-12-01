import pytest

# 导入第一层意图识别相关函数
from app.intent.rules import (
    match_intent,
    detect_domains,
    normalize_text,
)

# 导入意图识别相关枚举
from app.schemas.intent import (
    IntentType,
    IntentSource,
    HealthDomain,
)


# ==========================================
# 1. 明确业务意图测试（10条）
# ==========================================

# 使用参数化测试，让同一个测试函数执行多组测试数据
# text：用户输入
# expected：预期识别出的业务意图
@pytest.mark.parametrize(
    "text, expected",
    [
        # 生成健康计划
        ("帮我生成七天健康计划", IntentType.GENERATE_PLAN),

        # 生成运动计划
        ("制定一份运动计划", IntentType.GENERATE_PLAN),

        # 调整健康计划
        ("请帮我调整健康计划", IntentType.ADJUST_PLAN),

        # 查询健康计划
        ("查看我的健康计划", IntentType.QUERY_PLAN),

        # 查询本周计划
        ("查询本周计划", IntentType.QUERY_PLAN),

        # 查询健康画像
        ("查看我的健康画像", IntentType.QUERY_PROFILE),

        # 每周健康复盘
        ("帮我进行每周复盘", IntentType.WEEKLY_REVIEW),

        # 更新健康信息
        ("记录我的体重", IntentType.UPDATE_HEALTH_INFO),

        # 中文问候
        ("你好", IntentType.GREETING),

        # 英文问候
        ("Hello", IntentType.GREETING),
    ],
)
def test_explicit_intent(text, expected):
    """验证明确业务指令能够被第一层规则识别。"""

    # 调用第一层意图识别函数
    result = match_intent(text)

    # 验证识别出的意图是否符合预期
    assert result.intent == expected

    # 验证识别结果来自规则匹配
    assert result.source == IntentSource.RULE

    # 验证至少匹配了一条规则
    assert result.matched_rules

    # 打印测试结果，方便观察
    print(
        f"\n用户输入：{text}"
        f"\n预期意图：{expected.value}"
        f"\n实际意图：{result.intent.value}"
        f"\n识别来源：{result.source.value}"
    )


@pytest.mark.parametrize("action", ["制定", "调整"])
@pytest.mark.parametrize("object_text", ["旅游计划", "学习计划", "工作计划", "计划", "健康知识学习计划"])
def test_plan_rule_requires_explicit_health_object(action, object_text):
    result = match_intent(f"帮我{action}{object_text}")
    assert result.intent == IntentType.UNKNOWN
    assert result.source == IntentSource.UNKNOWN
    assert not result.matched_rules


# ==========================================
# 2. 否定与歧义识别测试（11条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        # 否定表达
        "不要生成健康计划",
        "我不想制定运动计划",

        # 取消操作
        "取消本周健康计划",

        # 计划评估，不是生成计划
        "我的健康计划合理吗？",

        # 同时包含多个业务意图
        "帮我生成健康计划，同时记录体重",

        # 依赖历史上下文
        "调整刚才的运动计划",
        "那就改成20分钟吧",

        # 假设性问题
        "如果我很累，是否需要减少运动",

        # 普通健康咨询
        "我最近睡眠质量不太好",

        # 非健康业务请求
        "帮我写一个Java排序算法",

        # 询问流程，而不是实际生成计划
        "生成健康计划的流程",
    ],
)
def test_ambiguous_intent(text):
    """验证复杂请求不会被规则错误识别。"""

    # 执行第一层意图识别
    result = match_intent(text)

    # 复杂请求应该返回 UNKNOWN
    assert result.intent == IntentType.UNKNOWN

    # 不能标记为规则识别成功
    assert result.source == IntentSource.UNKNOWN

    # 验证没有成功匹配的规则
    assert not result.matched_rules

    print(
        f"\n用户输入：{text}"
        f"\n识别意图：{result.intent.value}"
        f"\n识别原因：{result.reason}"
    )


# ==========================================
# 3. 空输入测试（2条）
# ==========================================

@pytest.mark.parametrize(
    "text",
    [
        "",       # 空字符串
        "   ",    # 只有空格
    ],
)
def test_empty_input(text):
    """验证空输入不会导致异常。"""

    result = match_intent(text)

    # 空输入不能识别出有效业务意图
    assert result.intent == IntentType.UNKNOWN

    # 验证识别来源
    assert result.source == IntentSource.UNKNOWN

    print(f"\n空输入处理结果：{result.reason}")


# ==========================================
# 4. 健康领域识别测试（5条）
# ==========================================

@pytest.mark.parametrize(
    "text, expected",
    [
        # 单一睡眠领域
        (
            "如何改善睡眠",
            {HealthDomain.SLEEP},
        ),

        # 单一慢性病管理领域
        (
            "如何控制血糖",
            {HealthDomain.CHRONIC_CONDITION},
        ),

        # 单一心理健康领域
        (
            "最近心理压力很大",
            {HealthDomain.MENTAL_HEALTH},
        ),

        # 同时涉及营养与运动
        (
            "我想改善饮食和运动习惯",
            {
                HealthDomain.NUTRITION,
                HealthDomain.EXERCISE,
            },
        ),

        # 减肥同时涉及营养与运动
        (
            "帮我制定减肥计划",
            {
                HealthDomain.NUTRITION,
                HealthDomain.EXERCISE,
            },
        ),
    ],
)
def test_detect_domains(text, expected):
    """验证健康领域能够正确识别，支持多领域。"""

    # 调用健康领域识别函数
    domains = detect_domains(text)

    # 转换为集合后比较，不关心列表元素顺序
    assert set(domains) == expected

    print(
        f"\n用户输入：{text}"
        f"\n识别领域：{[d.value for d in domains]}"
    )


# ==========================================
# 5. 文本预处理测试（1条）
# ==========================================

def test_normalize_text():
    """验证全角字符、空格、大小写和标点处理。"""

    # 原始输入包含全角英文、空格及感叹号
    original = "  ＨＥＬＬＯ！  "

    # 执行文本标准化
    normalized = normalize_text(original)

    # 验证处理结果
    assert normalized == "hello"

    print(
        f"\n原始文本：{original}"
        f"\n处理结果：{normalized}"
    )


# ==========================================
# 6. 结构化结果测试（1条）
# ==========================================

def test_intent_result_serialization():
    """验证 IntentResult 能正确转换为 JSON 兼容数据。"""

    # 执行意图识别
    result = match_intent(
        "帮我制定减肥计划"
    )

    # 将 Pydantic 对象转换为 JSON 兼容字典
    # 枚举成员也会转换为对应的字符串值
    data = result.model_dump(
        mode="json"
    )

    # 验证业务意图
    assert data["intent"] == "GENERATE_PLAN"

    # 验证识别来源
    assert data["source"] == "RULE"

    # 验证健康领域
    assert set(data["domains"]) == {
        "NUTRITION",
        "EXERCISE",
    }

    # 验证匹配规则
    assert "generate_plan" in data["matched_rules"]

    # 验证当前规则识别结果没有要求澄清
    assert data["requires_clarification"] is False

    print(f"\n结构化结果：{data}")
