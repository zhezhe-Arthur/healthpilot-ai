from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    Request,
)

from app.runtime_context import BusinessRequestContext


from typing import Annotated

from app.api.dependencies import (
    require_chat_access,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)
from fastapi import Response
from app.api.dependencies import require_service_auth
from app.schemas.agent_approval import (
    AgentResumeRequest,
    AgentResumeResponse,
    AgentResumeAckRequest,
    WaitingApprovalResponse,
)

from app.runtime import (
    resume_memory_approval,
    acknowledge_memory_approval,
    ApprovalResumeConflict,
)
from app.memory.pending_interrupt_repository import PendingInterruptConflictError, PendingInterruptStorageError

from app.infrastructure.thread_ownership import (
    require_thread_owner,
)

import logging

from app.infrastructure.thread_ownership import resolve_owned_thread, resolve_reserved_thread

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
) -> ChatResponse | WaitingApprovalResponse:
    """
    将内部 RuntimeResult 转换为 HTTP 响应结构。

    只暴露外部业务服务需要的数据，
    不直接暴露内部完整路由对象。
    """

    if result.status == "WAITING_APPROVAL":
        return WaitingApprovalResponse(
            thread_id=result.thread_id,
            approval_request=result.approval_request,
            messages=result.messages,
        )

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
    response_model=ChatResponse | WaitingApprovalResponse,
)

def chat(
    request: ChatRequest,
    http_request: Request,
    context: Annotated[
        AuthenticatedContext,
        Depends(require_chat_access),
    ],
) -> ChatResponse | WaitingApprovalResponse:
    # 获取应用启动时创建的 Health Agent
    health_agent = getattr(
        http_request.app.state,
        "health_agent",
        None,
    )

    # Agent 未就绪时禁止处理请求
    if health_agent is None:

        logger.error(
            "Health Agent 尚未初始化"
        )

        raise HTTPException(
            status_code=503,
            detail="Agent 服务尚未就绪。",
        )

    # 获取应用级持久化安全状态注册表
    registry = getattr(
        http_request.app.state,
        "safe_checkpoint_registry",
        None,
    )

    # 禁止正式请求静默降级到内存模式
    if registry is None:

        logger.error(
            "安全 Checkpoint 注册表尚未初始化"
        )

        raise HTTPException(
            status_code=503,
            detail="会话状态服务尚未就绪。",
        )

    # 获取持久化会话归属 Repository
    thread_ownership_repository = getattr(
        http_request.app.state,
        "thread_ownership_repository",
        None,
    )

    # 会话归属服务必须可用
    if thread_ownership_repository is None:

        logger.error(
            "会话归属 Repository 尚未初始化"
        )

        raise HTTPException(
            status_code=503,
            detail="会话服务尚未就绪。",
        )

    # 创建新会话或验证已有会话归属
    if request.initial_thread_id is not None:
        if not context.delegation_token:
            raise HTTPException(status_code=403, detail="缺少新会话委托凭证")
        thread_id = resolve_reserved_thread(
            user_id=context.user_id, thread_id=request.initial_thread_id, repository=thread_ownership_repository,
        )
    else:
        thread_id = resolve_owned_thread(
            user_id=context.user_id, thread_id=request.thread_id, repository=thread_ownership_repository,
        )
    try:
        # 获取应用级共享Java业务客户端
        java_client = getattr(
            http_request.app.state,
            "java_business_client",
            None,
        )
        # 构造本次请求独立的业务上下文
        business_context = None

        if java_client is not None:
            business_context = BusinessRequestContext(

                auth_context=context,
                java_client=java_client,

                environment_service=getattr(
                    http_request.app.state,
                    "environment_service",
                    None,
                ),
            )

        pending = getattr(http_request.app.state, "pending_interrupt_repository", None)
        approval_options = {"pending_repository": pending} if pending is not None else {}
        # 执行Runtime
        result = run_request(
            request.message,
            thread_id=thread_id,
            # 持久化 Health Agent
            health_agent=health_agent,
            # 持久化安全状态注册表
            registry=registry,
            # 本次请求的可信业务上下文
            business_context=business_context,
            **approval_options,
        )
        return to_chat_response(result)
    except (ApprovalResumeConflict, PendingInterruptConflictError):
        raise HTTPException(status_code=409, detail="请先处理当前会话的审批") from None
    except PendingInterruptStorageError:
        raise HTTPException(status_code=503, detail="审批状态暂不可用，请使用原消息重试") from None
    except Exception as exc:
        logger.error(
            "Chat API 执行异常：%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="Agent 服务暂时无法处理请求。",
        ) from exc

@router.post(
    "/resume",
    response_model=AgentResumeResponse,
)
def resume(
    request: AgentResumeRequest,
    http_request: Request,
    context: Annotated[
        AuthenticatedContext,
        Depends(require_chat_access),
    ],
) -> AgentResumeResponse:

    state = http_request.app.state

    if not context.delegation_token:
        raise HTTPException(status_code=403, detail="缺少审批委托凭证")

    require_thread_owner(
        user_id=context.user_id,
        thread_id=request.thread_id,
        repository=state.thread_ownership_repository,
    )

    business_context = BusinessRequestContext(
        auth_context=context,
        java_client=state.java_business_client,
        environment_service=state.environment_service,
    )

    try:
        return resume_memory_approval(
            request,
            user_id=context.user_id,
            agent=state.health_agent,
            registry=state.safe_checkpoint_registry,
            pending_repository=state.pending_interrupt_repository,
            business_context=business_context,
        )

    except (ApprovalResumeConflict, PendingInterruptConflictError):
        raise HTTPException(
            status_code=409,
            detail="审批恢复状态不匹配",
        )

    except Exception as exc:

        logger.warning(
            "审批恢复失败：%s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="审批恢复暂未完成",
        ) from exc

@router.post(
    "/resume/ack",
    status_code=204,
    response_class=Response,
)
def resume_ack(
    request: AgentResumeAckRequest,
    http_request: Request,
    context: Annotated[
        AuthenticatedContext,
        Depends(require_service_auth),
    ],
):

    state = http_request.app.state

    if not context.delegation_token:
        raise HTTPException(status_code=403, detail="缺少审批委托凭证")

    require_thread_owner(
        user_id=context.user_id,
        thread_id=request.thread_id,
        repository=state.thread_ownership_repository,
    )

    try:
        acknowledge_memory_approval(
            request,
            user_id=context.user_id,
            pending_repository=state.pending_interrupt_repository,
        )

    except (ApprovalResumeConflict, PendingInterruptConflictError):
        raise HTTPException(
            status_code=409,
            detail="审批确认状态不匹配",
        )
    except Exception as exc:
        logger.warning("审批确认失败：%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="审批确认暂未完成") from exc

    return Response(status_code=204)
