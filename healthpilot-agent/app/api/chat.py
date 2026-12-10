from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
)

from typing import Annotated

from app.api.dependencies import (
    require_chat_access,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)


import logging

from app.infrastructure.thread_ownership import resolve_owned_thread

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
    response_model=ChatResponse,
)

def chat(
    request: ChatRequest,
    context: Annotated[
        AuthenticatedContext,
        Depends(require_chat_access),
    ],
) -> ChatResponse:
    # 1. 创建新会话或校验已有会话归属
    #
    # 注意：必须放在下面的try之外，
    # 否则权限异常会被错误转换为500。
    thread_id = resolve_owned_thread(
        user_id=context.user_id,
        thread_id=request.thread_id,
    )
    try:
        # 2. 执行Runtime
        result = run_request(
            request.message,
            # 只传入已经授权的会话ID
            thread_id=thread_id,
        )
        # 防止内部错误导致返回其他会话ID
        if result.thread_id != thread_id:

            raise RuntimeError(
                "Runtime返回了非预期会话ID"
            )

        # 3. 转换响应结构
        response = to_chat_response(
            result
        )
        return response
    except Exception as exc:
        logger.error(
            "Chat API 执行异常：%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="Agent 服务暂时无法处理请求。",
        ) from exc
