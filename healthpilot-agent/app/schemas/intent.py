# 导入枚举类，用于定义固定范围的业务类型
from enum import Enum

# BaseModel：定义结构化数据模型
# ConfigDict：配置 Pydantic 模型的行为
# Field：配置字段默认值及校验规则
from pydantic import BaseModel, ConfigDict, Field



# 1. 业务意图类型
class IntentType(str, Enum):
    """定义系统支持的业务意图类型。"""

    # 用户问候，例如：你好、早上好
    GREETING = "GREETING"

    # 健康咨询，例如：如何改善睡眠质量
    HEALTH_CHAT = "HEALTH_CHAT"

    # 生成健康计划，例如：帮我制定七天运动计划
    GENERATE_PLAN = "GENERATE_PLAN"

    # 调整已有健康计划，例如：减少下周运动量
    ADJUST_PLAN = "ADJUST_PLAN"

    # 查询健康计划，例如：查看本周健康计划
    QUERY_PLAN = "QUERY_PLAN"

    # 查询健康画像，例如：查看我的健康档案
    QUERY_PROFILE = "QUERY_PROFILE"

    # 更新健康信息，例如：记录当前体重
    UPDATE_HEALTH_INFO = "UPDATE_HEALTH_INFO"

    # 每周健康复盘，例如：分析上周计划执行情况
    WEEKLY_REVIEW = "WEEKLY_REVIEW"

    # 超出系统业务范围，例如：编写 Java 排序算法
    OUT_OF_SCOPE = "OUT_OF_SCOPE"

    # 无法确定用户意图，需要下一层继续识别
    UNKNOWN = "UNKNOWN"


# 2. 健康业务领域
class HealthDomain(str, Enum):
    """定义用户请求涉及的健康专业领域。"""

    # 饮食营养，对应 nutrition Skill
    NUTRITION = "NUTRITION"

    # 运动管理，对应 exercise Skill
    EXERCISE = "EXERCISE"

    # 睡眠管理，对应 sleep Skill
    SLEEP = "SLEEP"

    # 心理健康，对应 mental_health Skill
    MENTAL_HEALTH = "MENTAL_HEALTH"

    # 慢性病管理，对应 chronic_condition_support Skill
    CHRONIC_CONDITION = "CHRONIC_CONDITION"

    # 综合健康，不局限于某一个具体领域
    GENERAL_HEALTH = "GENERAL_HEALTH"



# 3. 意图识别来源
class IntentSource(str, Enum):
    """标识意图识别结果来自哪一层识别机制。"""

    # 第一层：关键词、正则表达式等确定性规则匹配
    RULE = "RULE"

    # 第二层：小型语言模型，例如 Qwen3-1.7B
    SMALL_LLM = "SMALL_LLM"

    # 第三层：大型语言模型，例如 DeepSeek
    LARGE_LLM = "LARGE_LLM"

    # 当前尚未获得明确的意图识别结果
    UNKNOWN = "UNKNOWN"



# 4. 统一意图识别结果
class IntentResult(BaseModel):
    """
    统一意图识别结果的数据结构。

    无论是关键词匹配、小模型识别还是大模型识别，
    最终都需要返回该数据结构。

    Runtime 和 Router 根据该结构决定后续业务流程。
    """

    # 配置 Pydantic 数据模型
    model_config = ConfigDict(

        # 禁止传入未定义的额外字段
        # 防止 LLM 返回不符合约定的数据结构
        extra="forbid",
    )

    # 用户的主要业务意图
    # 必填字段，必须属于 IntentType 枚举
    intent: IntentType

    # 用户请求涉及的健康领域
    # 使用列表，因为一个请求可能涉及多个健康领域
    # default_factory=list 为每个实例创建独立的空列表
    domains: list[HealthDomain] = Field(
        default_factory=list
    )

    # 意图识别结果的来源
    # 默认 UNKNOWN，表示尚未确定识别来源
    source: IntentSource = IntentSource.UNKNOWN

    # 成功匹配的规则名称
    # 用于日志记录、问题排查和规则命中率统计
    # 如果由 LLM 识别，该字段通常为空列表
    matched_rules: list[str] = Field(
        default_factory=list
    )

    # 是否需要向用户进一步确认意图
    # True：信息不足或者存在歧义，需要追问
    # False：当前意图不需要额外澄清
    requires_clarification: bool = False

    # 需要向用户提出的澄清问题
    # str | None 表示该字段可以是字符串或者 None
    # 默认 None，表示暂时没有需要提出的问题
    clarification_question: str | None = None

    # 意图识别原因
    # 用于记录规则匹配依据或模型分类说明
    # 主要用于开发调试、日志记录和问题分析
    reason: str = ""