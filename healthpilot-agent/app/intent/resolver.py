import logging
import time

# 导入第一层规则意图识别
from app.intent.rules import match_intent

# 导入第二层小模型意图识别
from app.intent.classifier import classify_with_small_llm

# 导入统一意图识别数据结构
from app.schemas.intent import (
    IntentType,
    IntentSource,
    IntentResult,
)

from app.memory.context_loader import (
    ContextMessage,
)

from collections.abc import Callable

# 创建日志对象
logger = logging.getLogger(__name__)

# 1. 定义默认澄清问题
DEFAULT_CLARIFICATION_QUESTION = (
    "请问你是想咨询健康问题、"
    "制定健康计划、调整已有计划，"
    "还是管理个人健康信息？"
)



# 2. 无效输入处理
def _invalid_input_result(
    reason: str,
    question: str,
) -> IntentResult:
    """构造无效输入的统一返回结果。"""

    return IntentResult(

        # 无法识别有效业务意图
        intent=IntentType.UNKNOWN,

        # 未经过有效的意图识别
        source=IntentSource.UNKNOWN,

        # 要求用户重新提供信息
        requires_clarification=True,

        # 告诉用户需要补充什么
        clarification_question=question,

        # 记录处理原因
        reason=reason,
    )



# 3. 完善意图识别结果
def _finalize_result(
    result: IntentResult,
) -> IntentResult:
    """
    对 L2 返回的结果进行统一处理。

    处理以下情况：

    1. 纯否定指令
    2. 缺少历史上下文
    3. 模型正常识别
    4. 模型无法确定意图
    5. 模型服务调用失败
    """


    # 情况1：用户明确拒绝执行某项操作

    if (
        result.source == IntentSource.RULE
        and "negative_only" in result.matched_rules
    ):

        # 不执行任何业务
        # 不要求用户再次澄清
        return result

    # 情况2：模型服务调用失败

    if (
        result.intent == IntentType.UNKNOWN
        and result.source == IntentSource.UNKNOWN
    ):

        # 服务异常不是用户表达不清楚
        # 因此不应该要求用户重新描述需求
        return result

    # 情况3：存在需要澄清的意图

    if (
        result.intent == IntentType.UNKNOWN
        or result.requires_clarification
    ):

        # 优先保留已有的澄清问题
        # 例如缺少历史上下文时生成的问题
        question = (
            result.clarification_question
            or DEFAULT_CLARIFICATION_QUESTION
        )

        # 创建新的 IntentResult 对象
        # 不直接修改原来的识别结果
        return result.model_copy(
            update={
                "requires_clarification": True,
                "clarification_question": question,
            }
        )

    # 情况4：成功识别业务意图

    return result



# 4. 统一意图识别入口

def resolve_intent(
    user_text: str,
    *,
    history: list[ContextMessage] | None = None,
    history_loader: (
        Callable[[], list[ContextMessage]] | None
    ) = None,
) -> IntentResult:
    """
    HealthPilot AI 统一意图识别入口。

    执行顺序：
    1. 输入校验
    2. L1 确定性规则匹配
    3. 按需加载历史上下文
    4. L2 小模型语义识别
    5. 结果整理与澄清处理
    6. 返回统一 IntentResult

    不负责执行具体业务。
    不调用大型 LLM 进行二次分类。
    """

    # 记录整个意图识别流程的开始时间
    start_time = time.perf_counter()

    # 去除用户输入首尾空格
    user_text = user_text.strip()

    # 第一步：输入校验

    # 空输入直接返回，不调用模型
    if not user_text:

        return _invalid_input_result(
            reason="用户输入为空",
            question="请输入你想咨询的健康问题。",
        )

    # 限制输入长度，避免过长请求
    if len(user_text) > 12000:

        return _invalid_input_result(
            reason="用户输入过长",
            question="请适当缩短输入内容后重新发送。",
        )

    # 第二步：L1 规则匹配

    rule_result = match_intent(
        user_text
    )

    # 如果规则成功识别业务意图
    if rule_result.intent != IntentType.UNKNOWN:

        # 记录识别来源及耗时
        logger.info(
            "L1 意图识别成功：intent=%s, elapsed=%.3fs",
            rule_result.intent.value,
            time.perf_counter() - start_time,
        )

        # 直接返回，不加载历史，不调用 L2
        return rule_result

    # 第三步：按需加载历史上下文

    # L1 未能识别意图时，才加载历史消息
    # 如果已经显式传入 history，则不重复加载
    if history is None and history_loader is not None:

        # 执行调用方传入的历史加载函数
        # 加载异常交给 Runtime 处理
        history = history_loader()

    # 第四步：L2 小模型语义识别

    logger.info(
        "L1 未明确识别意图，进入 L2"
    )

    # 存在历史消息时，将上下文传递给小模型
    if history:
        model_result = classify_with_small_llm(
            user_text,
            history=history,
        )

    else:

        # 保留原有无历史上下文的调用方式
        model_result = classify_with_small_llm(
            user_text
        )

    # 第五步：统一结果处理
    result = _finalize_result(
        model_result
    )

    # 记录整个意图识别流程耗时
    logger.info(
        "意图识别完成："
        "intent=%s, source=%s, "
        "clarification=%s, elapsed=%.3fs",
        result.intent.value,
        result.source.value,
        result.requires_clarification,
        time.perf_counter() - start_time,
    )

    return result
