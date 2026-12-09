from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
)

from app.infrastructure.rate_limiter import (
    check_global_rate_limit,
    RateLimitExceededError,
)

import logging

from fastapi import (
    APIRouter,
    HTTPException,
)

from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
)

from app.runtime import (
    RuntimeResult,
    run_request,
)


# 1. 初始化日志对象
logger = logging.getLogger(__name__)


# 2. 创建 Chat API 路由

router = APIRouter(

    # 当前模块所有接口的统一路径前缀
    prefix="/api/v1/agent",

    # Swagger 文档中的接口分组
    tags=["Agent"],
)

# 全局请求限流依赖
def require_global_rate_limit() -> None:
    """
    在执行 Agent 之前检查全局请求额度。
    """

    result = check_global_rate_limit()

    if not result.allowed:

        raise RateLimitExceededError(
            scope="global",
            result=result,
        )


# 3. RuntimeResult 转换为 ChatResponse

def to_chat_response(
    result: RuntimeResult,
) -> ChatResponse:
    """
    将内部 RuntimeResult 转换为 HTTP 响应结构。

    只暴露外部业务服务需要的数据，
    不直接暴露内部完整路由对象。
    """

    # 默认没有识别到业务意图
    intent = None

    # 如果存在路由结果
    if result.route is not None:

        # 从路由结果中提取原始业务意图
        intent = result.route.intent_result.intent

    # 只有 READY 状态才允许返回有效业务数据
    # REVIEW 和 REJECT 状态不返回候选业务结果
    is_ready = result.status == "READY"

    # 创建对外接口响应
    return ChatResponse(

        # 业务执行状态
        status=result.status,

        # 会话标识
        thread_id=result.thread_id,

        # 本次业务意图
        intent=intent,

        # 模型回答或结构化业务数据
        data=result.data if is_ready else None,

        # 提示、警告或异常说明
        messages=result.messages,

        # 待用户确认的健康记忆
        memory_candidates=(
            result.memory_candidates
            if is_ready else []
        ),

        # 健康计划调整依据
        adjustment_target=(
            result.adjustment_target
            if is_ready else None
        ),
    )


# 4. Agent 对话接口
@router.post(
    "/chat",

    # 声明接口响应结构
    response_model=ChatResponse,

    # 执行接口之前进行全局限流检查
    dependencies=[
        Depends(require_global_rate_limit),
    ],
)

def chat(
    request: ChatRequest,
) -> ChatResponse:
    """
    HealthPilot AI 统一对话接口。

    支持：

    1. 健康咨询。
    2. 非健康领域轻量问答。
    3. 多轮会话。
    4. 意图识别。
    5. 安全审查。
    6. 健康记忆候选返回。

    需要可信业务参数的计划类任务，
    暂由 Runtime 返回 REVIEW。
    """

    try:

        # 第一步：执行 Runtime
        result = run_request(

            # 当前用户输入
            request.message,

            # 会话标识
            # None 表示由 Runtime 创建新会话
            thread_id=request.thread_id,
        )

        # 第二步：转换响应结构
        response = to_chat_response(
            result
        )

        # 第三步：返回 HTTP 响应
        return response

    except Exception as exc:

        # 只记录异常类型
        # 不记录用户健康数据、模型密钥等信息
        logger.error(
            "Chat API 执行异常：%s",
            type(exc).__name__,
        )

        # 返回统一的服务器错误
        # 禁止向外部暴露 Python 异常详情
        raise HTTPException(
            status_code=500,
            detail="Agent 服务暂时无法处理请求。",
        ) from exc
