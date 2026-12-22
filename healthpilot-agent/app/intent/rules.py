import re
import unicodedata

from app.schemas.intent import (
    IntentType,
    IntentSource,
    HealthDomain,
    IntentResult,
)

# 1. 健康领域关键词
DOMAIN_KEYWORDS = {
    HealthDomain.NUTRITION: (
        "饮食", "营养", "吃饭", "食物",
        "早餐", "午餐", "晚餐", "蛋白质",
        "热量", "减肥", "减脂",
    ),

    HealthDomain.EXERCISE: (
        "运动", "健身", "跑步", "游泳",
        "散步", "步行", "锻炼", "力量训练",
        "减肥", "减脂",
    ),

    HealthDomain.SLEEP: (
        "睡眠", "睡觉", "失眠", "熬夜",
        "起床", "作息", "打鼾",
    ),

    HealthDomain.MENTAL_HEALTH: (
        "心理", "情绪", "焦虑", "压力",
        "抑郁", "心情",
    ),

    HealthDomain.CHRONIC_CONDITION: (
        "慢性病", "高血压", "糖尿病",
        "血压", "血糖", "血脂",
    ),
}


# 2. 业务规则

# 只接受明确的健康计划对象；其他修饰或对象交给 L2 判断。
HEALTH_PLAN_OBJECT = (
    r"(?:健康|运动|健身|锻炼|饮食|营养|减肥|减脂|睡眠|作息|心理健康|慢性病管理)"
    r"(?:计划|方案)"
)
PLAN_MODIFIERS = r"(?:一下)?(?:一份|一个)?(?:我的)?(?:本周|下周|这周|七天|7天|一周)?(?:的)?"
GENERATION_DATE = r"(?:本周一|这周一|下周一|下下周一?|下个?星期|下个月|\d{4}-\d{2}-\d{2})(?:的)?"

INTENT_RULES = {
    IntentType.GENERATE_PLAN: (
        r"(生成|制定|创建|安排|制订|规划)"
        + rf"(?:{PLAN_MODIFIERS}|{GENERATION_DATE})" + HEALTH_PLAN_OBJECT,
    ),

    IntentType.ADJUST_PLAN: (
        r"(修改|调整|更新|重新安排)"
        + PLAN_MODIFIERS + HEALTH_PLAN_OBJECT,
    ),

    IntentType.QUERY_PLAN: (
        r"(查看|查询|显示|打开)"
        r".{0,12}"
        r"(健康计划|运动计划|饮食计划|睡眠计划|本周计划|下周计划)$",
    ),

    IntentType.QUERY_PROFILE: (
        r"(查看|查询|显示|打开)"
        r".{0,12}"
        r"(健康画像|健康档案|健康信息)$",
    ),

    IntentType.WEEKLY_REVIEW: (
        r"(开始|进行|生成|查看)?"
        r"(我的)?"
        r"(每周|本周|上周)?"
        r"(健康复盘|每周复盘)$",
    ),

    IntentType.UPDATE_HEALTH_INFO: (
        r"(记录|更新|保存)"
        r".{0,16}"
        r"(体重|身高|血压|血糖|健康信息)$",
    ),
}



# 3. 歧义与复杂意图规则
NEGATION_PATTERN = re.compile(
    r"不要|不需要|不用|不想|暂时不|取消|停止|别再"
)


COMPLEX_PATTERN = re.compile(
    r"另外|同时|顺便|然后|而且|但是|并且|"
    r"如果|假如|或者|还是|是否|能否|"
    r"合理吗|怎么样|怎么做"
)


CONTEXT_PATTERN = re.compile(
    r"刚才|之前那个|上一个|那个计划|"
    r"改成|照旧|保持不变|再少一点|再多一点"
)


GREETING_PATTERN = re.compile(
    r"^(你好|您好|早上好|下午好|晚上好|hi|hello)$",
    re.IGNORECASE,
)



# 4. 文本预处理
def normalize_text(text: str) -> str:
    """统一全角、半角字符和空白。"""

    text = unicodedata.normalize(
        "NFKC",
        text,
    )

    text = text.strip().lower()

    text = re.sub(r"\s+", " ", text)

    return text.rstrip("。！!？?")



# 5. 健康领域识别
def detect_domains(
    text: str,
) -> list[HealthDomain]:
    """支持同时识别多个健康领域。"""

    domains = []

    for domain, keywords in DOMAIN_KEYWORDS.items():

        if any(
            keyword in text
            for keyword in keywords
        ):
            domains.append(domain)

    return domains


# 6. 无法识别的统一结果
def unknown_result(
    reason: str,
    domains: list[HealthDomain] | None = None,
) -> IntentResult:

    return IntentResult(
        intent=IntentType.UNKNOWN,
        domains=domains or [],
        source=IntentSource.UNKNOWN,
        reason=reason,
    )


# 7. 第一层意图识别入口
def match_intent(
    user_text: str,
) -> IntentResult:
    """
    基于规则的确定性意图识别。

    仅匹配明确的业务请求。
    无法确定时交给下一层 LLM。
    """

    text = normalize_text(user_text)

    if not text:
        return unknown_result(
            "用户输入为空"
        )

    domains = detect_domains(text)

    # 问候
    if GREETING_PATTERN.fullmatch(text):
        return IntentResult(
            intent=IntentType.GREETING,
            source=IntentSource.RULE,
            matched_rules=["greeting"],
            reason="匹配问候规则",
        )

    # 明确的环境查询请求
    if ENVIRONMENT_QUERY_PATTERN.fullmatch(text):
        return IntentResult(

            intent=IntentType.HEALTH_CHAT,

            domains=[
                HealthDomain.GENERAL_HEALTH
            ],

            source=IntentSource.RULE,

            matched_rules=[
                "environment_query"
            ],

            reason="明确的环境信息查询",
        )

    # 否定指令不能直接执行
    if NEGATION_PATTERN.search(text):
        return unknown_result(
            "包含否定表达，需要语义识别",
            domains,
        )

    # 多意图及复杂表达
    if (
        COMPLEX_PATTERN.search(text)
        or re.search(r"[，,。；;！？!?]", text)
    ):
        return unknown_result(
            "可能包含复杂或多个业务意图",
            domains,
        )

    # 依赖历史上下文
    if CONTEXT_PATTERN.search(text):
        return unknown_result(
            "可能依赖历史会话上下文",
            domains,
        )

    matched_intents = []

    for intent, patterns in INTENT_RULES.items():

        for pattern in patterns:

            if re.fullmatch(
                rf"(?:请|帮我|请帮我|给我|为我|我想)?"
                rf"\s*{pattern}",
                text,
            ):
                matched_intents.append(intent)
                break

    # 没有明确匹配
    if not matched_intents:
        return unknown_result(
            "未匹配明确业务规则",
            domains,
        )

    # 多个规则冲突
    if len(matched_intents) > 1:
        return unknown_result(
            "多个业务意图规则发生冲突",
            domains,
        )

    intent = matched_intents[0]

    return IntentResult(
        intent=intent,
        domains=domains,
        source=IntentSource.RULE,
        matched_rules=[
            intent.value.lower()
        ],
        reason="匹配明确业务指令",
    )

ENVIRONMENT_QUERY_PATTERN = re.compile(
    r"(?:请|帮我|请帮我)?"
    r"(?:查询|查看|看看)?"
    r"(?:今天|今日|当前|本地|最近|未来七天)?"
    r"(?:的)?"
    r"(?:天气|气温|空气质量|日照|日出日落|气象预警)"
    r"(?:怎么样|如何|情况|是多少|信息|预报)?"
)
