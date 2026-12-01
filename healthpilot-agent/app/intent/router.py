import logging

from app.schemas.intent import (
    IntentType,
    IntentSource,
    IntentResult,
)

from app.schemas.route import (
    RouteTarget,
    RouteResult,
)

from app.intent.resolver import (
    DEFAULT_CLARIFICATION_QUESTION,
)


# 创建日志对象
logger = logging.getLogger(__name__)



# 1. 固定回复
GREETING_MESSAGE = (
    "你好，我是 HealthPilot AI 健康管理助手。"
    "我可以帮助你进行健康咨询、制定健康计划，"
    "以及改善饮食、运动和睡眠习惯。"
)

OUT_OF_SCOPE_MESSAGE = (
    "我是专注于健康管理的 AI 助手，"
    "目前主要支持健康咨询、健康计划及健康信息管理。"
)

NO_ACTION_MESSAGE = (
    "好的，本次不会执行该操作。"
)

SERVICE_ERROR_MESSAGE = (
    "当前意图识别服务暂时不可用，"
    "请稍后重新尝试。"
)



# 2. 业务意图与路由目标映射

# 使用字典管理业务路由关系
# 避免大量 if elif 判断
INTENT_ROUTE_MAP = {

    IntentType.HEALTH_CHAT:
        RouteTarget.HEALTH_AGENT,

    IntentType.GENERATE_PLAN:
        RouteTarget.GENERATE_PLAN,

    IntentType.ADJUST_PLAN:
        RouteTarget.ADJUST_PLAN,

    IntentType.QUERY_PLAN:
        RouteTarget.QUERY_PLAN,

    IntentType.QUERY_PROFILE:
        RouteTarget.QUERY_PROFILE,

    IntentType.UPDATE_HEALTH_INFO:
        RouteTarget.UPDATE_HEALTH_INFO,

    IntentType.WEEKLY_REVIEW:
        RouteTarget.WEEKLY_REVIEW,
}


# 3. 构造统一路由结果

def _build_route(
    target: RouteTarget,
    intent_result: IntentResult,
    reason: str,
    message: str | None = None,
) -> RouteResult:
    """统一创建路由结果并记录日志。"""

    # 记录路由信息
    # 不记录用户原始健康数据
    logger.info(
        "意图路由完成：intent=%s, target=%s, source=%s",
        intent_result.intent.value,
        target.value,
        intent_result.source.value,
    )

    # 返回统一路由结构
    return RouteResult(
        target=target,
        intent_result=intent_result,
        message=message,
        reason=reason,
    )



# 4. 业务路由入口

def route_intent(
    result: IntentResult,
) -> RouteResult:
    """
    根据意图识别结果选择业务处理目标。

    执行优先级：

    1. 用户澄清
    2. 纯否定指令
    3. 模型服务异常
    4. 固定问候
    5. 非健康业务
    6. 普通业务路由
    7. 未知意图兜底

    不直接执行 Agent、Tools 或数据库操作。
    """

    # 情况1：需要用户进一步澄清

    # 即使已识别出业务意图
    # 只要需要澄清，就不能直接执行
    if result.requires_clarification:

        return _build_route(
            target=RouteTarget.CLARIFICATION,
            intent_result=result,
            message=(
                result.clarification_question
                or DEFAULT_CLARIFICATION_QUESTION
            ),
            reason="用户需要补充必要信息",
        )

    # 情况2：用户明确拒绝执行某项操作

    if (
        result.intent == IntentType.UNKNOWN
        and result.source == IntentSource.RULE
        and "negative_only" in result.matched_rules
    ):

        return _build_route(
            target=RouteTarget.NO_ACTION,
            intent_result=result,
            message=NO_ACTION_MESSAGE,
            reason="用户明确表示不执行该操作",
        )

    # 情况3：意图模型服务异常

    if (
        result.intent == IntentType.UNKNOWN
        and result.source == IntentSource.UNKNOWN
    ):

        return _build_route(
            target=RouteTarget.SERVICE_ERROR,
            intent_result=result,
            message=SERVICE_ERROR_MESSAGE,
            reason="意图识别服务不可用",
        )

    # 情况4：用户问候

    if result.intent == IntentType.GREETING:

        return _build_route(
            target=RouteTarget.GREETING,
            intent_result=result,
            message=GREETING_MESSAGE,
            reason="用户问候",
        )

    # 情况5：超出业务范围

    if result.intent == IntentType.OUT_OF_SCOPE:

        return _build_route(
            target=RouteTarget.OUT_OF_SCOPE,
            intent_result=result,
            message=OUT_OF_SCOPE_MESSAGE,
            reason="请求超出健康管理业务范围",
        )

    # 情况6：普通业务路由

    # 根据业务意图获取对应路由目标
    target = INTENT_ROUTE_MAP.get(
        result.intent
    )

    # 找到对应的业务处理目标
    if target is not None:

        return _build_route(
            target=target,
            intent_result=result,
            reason="匹配业务路由",
        )

    # 情况7：未知意图兜底

    # 无法明确判断时，不执行任何业务
    # 要求用户补充必要信息
    return _build_route(
        target=RouteTarget.CLARIFICATION,
        intent_result=result,
        message=(
            result.clarification_question
            or DEFAULT_CLARIFICATION_QUESTION
        ),
        reason="无法确定具体业务处理目标",
    )