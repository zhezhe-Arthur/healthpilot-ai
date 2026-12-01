from enum import Enum

from pydantic import BaseModel, ConfigDict

from app.schemas.intent import IntentResult


# 1. 业务路由目标

class RouteTarget(str, Enum):
    """定义 Runtime 可以执行的业务处理目标。"""

    # 固定问候回复
    GREETING = "GREETING"

    # 健康咨询 Agent
    HEALTH_AGENT = "HEALTH_AGENT"

    # 生成健康计划
    GENERATE_PLAN = "GENERATE_PLAN"

    # 调整已有健康计划
    ADJUST_PLAN = "ADJUST_PLAN"

    # 查询健康计划
    QUERY_PLAN = "QUERY_PLAN"

    # 查询健康画像
    QUERY_PROFILE = "QUERY_PROFILE"

    # 健康信息提取及确认
    UPDATE_HEALTH_INFO = "UPDATE_HEALTH_INFO"

    # 每周健康复盘
    WEEKLY_REVIEW = "WEEKLY_REVIEW"

    # 超出业务范围
    OUT_OF_SCOPE = "OUT_OF_SCOPE"

    # 需要用户进一步澄清
    CLARIFICATION = "CLARIFICATION"

    # 用户明确拒绝执行操作
    NO_ACTION = "NO_ACTION"

    # 意图识别服务异常
    SERVICE_ERROR = "SERVICE_ERROR"



# 2. 统一路由结果
class RouteResult(BaseModel):
    """Intent Router 返回的结构化路由决策。"""

    # 禁止未定义字段
    model_config = ConfigDict(extra="forbid")

    # Runtime 后续应该选择的处理目标
    target: RouteTarget

    # 保留原始意图识别结果
    # 包括业务意图、健康领域、识别来源等
    intent_result: IntentResult

    # 固定回应或澄清问题
    # 需要 Agent 执行的业务通常不设置此字段
    message: str | None = None

    # 路由决策原因
    reason: str = ""