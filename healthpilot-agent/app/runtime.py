import json
import logging
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from app.services.long_term_memory import (
    build_plan_memory,
)
from app.guardrails.llm_guard import (
    check_output,
    guarded_call,
)
from app.guardrails.plan_guard import (
    check_weekly_plan,
)
from app.schemas.health_plan import PlanOperation, WeeklyPlan, WeeklyPlanRequest, to_java_draft
from pydantic import ValidationError
from app.agent.health_agent import extract_health_memory, model as base_model

from app.middleware.safety_middleware import (
    SafetyGuardException,
    SafetyServiceException,
    require_input_pass,
    require_output_pass,
    _approved_input,
    _approved_input_scope,
)
from app.guardrails.safety_response import (
    resolve_safety_response,
    resolve_service_failure,
)

import string

from app.runtime_context import (
    BusinessRequestContext,
    EnvironmentToolContext,
)
from app.services.plan_request_builder import PlanPreparationError, build_plan_request


from app.schemas.health_profile import (
    ActivityLevel,
    HealthProfileResponse,
)

from app.infrastructure.java_business_client import (
    JavaBusinessClientError,
    JavaBusinessAuthenticationError,
    JavaBusinessAccessDeniedError,
    JavaBusinessNotFoundError,
    JavaBusinessUnavailableError,
    JavaBusinessResponseError,
)

# 统一意图识别入口
from app.intent.resolver import resolve_intent

# 业务路由入口
from app.intent.router import route_intent

# 路由相关数据结构
from app.schemas.route import (
    RouteTarget,
    RouteResult,
)

from app.memory.checkpointer import (create_thread_id, build_thread_config)
from app.memory.context_loader import ContextMessage, load_safe_conversation_context, limit_context_messages
from app.memory.context_guard import require_context_pass, _context_review_scope
from app.memory.clarification import PendingClarification

from app.services.out_of_scope import generate_out_of_scope_answer

from threading import Event

from langgraph.types import Command

from app.schemas.agent_approval import (
    AgentApprovalRequest,
    AgentResumeRequest,
    AgentResumeResponse,
    AgentResumeAckRequest,
    ApprovalInterruptPayload,
)

from app.schemas.chat import ChatResponse

from app.runtime_context import (
    MemoryApprovalResumeContext,
)

from app.memory.pending_interrupt_repository import (
    InterruptStatus,
    PendingInterruptRecord,
    PendingInterruptRepository,
    PendingInterruptStorageError,
)

from app.memory.safe_checkpoint import (
    PausedAgentExecution,
    find_unregistered_approval,
    read_paused_checkpoint,
    validate_completed_checkpoint,
)

from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
    safe_checkpoint_registry,
    get_session_lock,
    prepare_safe_execution,
    invoke_checkpointed_agent,
    commit_agent_checkpoint,
)

from app.services.plan_environment import (
    build_plan_environment,
)

logger = logging.getLogger(__name__)

# 非健康领域问答模型
# 复用现有模型配置，限制最大输出 Token 数量
general_model = base_model.bind(
    max_tokens=512,
)

_request_history: ContextVar[dict | None] = ContextVar("request_history", default=None)


@contextmanager
def _intent_history_scope():
    token = _request_history.set({})
    try:
        yield
    finally:
        _request_history.reset(token)

class ApprovalResumeConflict(RuntimeError):
    """审批状态或会话状态与恢复请求不一致。"""
    pass

@dataclass
class RuntimeResult:
    """统一运行结果。"""

    status: str
    data: Any = None
    # 提示、警告及错误信息
    messages: list[str] = field(
        default_factory=list
    )

    # 待确认的健康记忆候选
    memory_candidates: list[dict] = field(
        default_factory=list
    )

    # 本次请求的意图识别及路由结果
    # 兼容之前直接调用 Runtime 的方式
    route: RouteResult | None = None

    # 保留调整依据，供 Java 保存前复核；不混入现有草稿 DTO。
    adjustment_target: dict | None = None

    # 当前健康咨询会话标识,其他业务暂时不使用该字段
    thread_id: str | None = None

    # 待人工审批的业务申请
    approval_request: AgentApprovalRequest | None = field(
        default=None,
        repr=False,
    )


def review(reason: str) -> RuntimeResult:
    """构造需要进一步处理的结果。"""

    return RuntimeResult(
        status="REVIEW",
        messages=[reason],
    )

def waiting_approval(
    thread_id: str,
    payload: ApprovalInterruptPayload,
) -> RuntimeResult:
    """构造等待用户确认的 Runtime 结果。"""

    return RuntimeResult(
        status="WAITING_APPROVAL",
        data=None,
        messages=[
            "请确认是否保存本次长期记忆修改。"
        ],
        thread_id=thread_id,
        approval_request=payload.approval_request,
    )

def handle_safety_exception(
    exc: SafetyGuardException,
) -> RuntimeResult:
    """统一处理安全审查异常。"""

    logger.warning(
        "安全审查未通过：stage=%s, decision=%s",
        exc.stage,
        exc.result.decision,
    )

    response = resolve_safety_response(
        stage=exc.stage,
        categories=exc.result.categories,
    )

    return RuntimeResult(
        status=exc.result.decision,
        data=None,
        messages=[response.message],
    )

def handle_safety_service_exception(
    exc: SafetyServiceException,
) -> RuntimeResult:
    """处理安全服务重试耗尽的情况。"""

    logger.warning(
        "安全服务不可用：stage=%s",
        exc.stage,
    )

    response = resolve_service_failure()

    return RuntimeResult(
        status="REVIEW",
        data=None,
        messages=[response.message],
    )

def extract_final_answer(result: dict) -> str | None:
    """获取当前轮次最终的自然语言回复。"""

    for message in reversed(result.get("messages", [])):

        message_type = getattr(message, "type", "")

        # 不读取上一轮对话中的回复
        if message_type == "human":
            break

        if message_type != "ai":
            continue

        # 跳过工具调用消息
        if getattr(message, "tool_calls", None):
            continue

        if (
            isinstance(message.content, str)
            and message.content.strip()
        ):
            return message.content

    return None


def extract_memory_candidates(
    user_text: str,
) -> tuple[list[dict], list[str]]:
    """
    提取健康记忆候选。

    记忆提取失败不影响已经通过审查的聊天回复。
    """

    try:
        extraction = extract_health_memory(user_text)

        if not extraction.candidates:
            return [], []

        # 记忆提取独立于 Agent，因此需要单独审查
        memory_guard = guarded_call(
            check_output,
            user_text,
            extraction.model_dump_json(
                by_alias=True
            ),
        )

        if (
            memory_guard is None
            or memory_guard.decision != "PASS"
        ):
            return [], [
                "候选记忆未通过安全审查，暂不提交"
            ]

        candidates = [
            item.model_dump(
                by_alias=True,
                mode="json",
            )
            for item in extraction.candidates
        ]

        return candidates, []

    except Exception:
        logger.exception("健康记忆提取异常")

        return [], [
            "本次健康记忆提取未成功"
        ]


def run_out_of_scope(
    user_text: str,
    *,
    model,
    fallback_message: str | None = None,
) -> RuntimeResult:
    """
    非健康领域轻量问答入口。

    直接调用普通语言模型，
    不使用 Agent、Tools、Skills 和健康记忆。

    model：
        外部传入的普通语言模型。

    fallback_message：
        普通模型调用失败时的固定降级回复。
    """

    try:
        # 1. 输入安全审查
        # 如果 Runtime 已经审查过相同输入，
        # 则复用本次请求的审查结果
        if _approved_input.get() != user_text:

            require_input_pass(user_text)

        # 2. 调用普通语言模型

        try:

            answer = generate_out_of_scope_answer(
                user_text,
                model=model,
            )

        # 安全异常不能进入普通模型降级流程
        except (
                SafetyGuardException,
                SafetyServiceException,
        ):
            raise

        # 普通模型服务异常才允许固定回复降级
        except Exception as exc:

            # 只记录异常类型
            # 避免日志泄露用户输入和模型配置
            logger.warning(
                "非健康领域模型调用失败：%s",
                type(exc).__name__,
            )

            # 普通模型不可用时使用固定回复
            return RuntimeResult(
                status="READY",
                data=(
                    fallback_message
                    or "我是专注于健康管理的AI助手，"
                    "暂时无法回答这个问题。"
                ),
            )

        # 3. 输出安全审查
        # 普通 Model 不经过 SafetyMiddleware，
        # 因此必须主动执行输出安全审查
        require_output_pass(
            user_text,
            answer,
        )

        # 4. 返回安全的模型回答

        return RuntimeResult(
            status="READY",
            data=answer,
        )

    # 5. 内容安全审查未通过
    except SafetyGuardException as exc:

        return handle_safety_exception(exc)

    # 6. 安全服务不可用

    except SafetyServiceException as exc:

        return handle_safety_service_exception(exc)

    # 7. 其他意外异常
    except Exception as exc:

        logger.warning(
            "非健康领域问答异常：%s",
            type(exc).__name__,
        )

        return review(
            "当前请求暂时无法处理，请稍后重试。"
        )


def run_health_chat(
    user_text: str,
    agent=None,
    *,
    thread_id: str | None = None,
    registry: SafeCheckpointRegistry | None = None,
    environment_context: EnvironmentToolContext | None = None,
    pending_repository: PendingInterruptRepository | None = None,
    user_id: int | None = None,
) -> RuntimeResult:
    """
    Health Agent 自然对话入口。

    支持：

    1. 自动创建会话。
    2. 恢复指定安全 Checkpoint。
    3. 隔离未提交的历史状态。
    4. 同一会话串行执行。
    5. 成功后提交安全状态。
    6. 失败后保留原有安全状态。
    """

    # 使用公共安全状态注册表
    # 测试时可以注入独立实例
    if registry is None:

        registry = safe_checkpoint_registry

    # 1. 创建或验证会话标识
    try:
        if thread_id is None:
            thread_id = create_thread_id()
        config = build_thread_config(
            thread_id
        )
        thread_id = config[
            "configurable"
        ]["thread_id"]

    except ValueError:

        return review(
            "无效的会话标识。"
        )
    # 2. 校验外部注入的 Health Agent
    stage = "validate_agent"
    try:
        if agent is None:
            raise RuntimeError(
                "未注入 Health Agent"
            )
        context_agent = agent

        # 获取当前会话执行锁
        stage = "get_session_lock"
        session_lock = get_session_lock(
            thread_id
        )
        # 3. 进入会话级临界区
        with session_lock:
            # 检查当前会话是否正在等待人工审批
            stage = "check_pending_approval"

            if pending_repository is not None:

                if user_id is None:
                    raise RuntimeError(
                        "人工审批缺少可信用户身份"
                    )

                pending_result = load_pending_approval_result(
                    agent,
                    thread_id=thread_id,
                    user_id=user_id,
                    registry=registry,
                    pending_repository=pending_repository,
                    user_text=user_text,
                )

                if pending_result is not None:
                    return pending_result
            # 直接咨询也必须先审查当前输入，再审查安全历史与当前输入的组合。
            stage = "require_input_pass"
            if _approved_input.get() != user_text:
                require_input_pass(user_text)
            stage = "load_clarification"
            pending = _clarification_history(thread_id, registry)
            stage = "load_safe_history"
            if registry.exists(thread_id) or pending:
                _load_intent_history(user_text, thread_id, agent=context_agent, registry=registry)

            # 获取安全执行起点
            stage = "prepare_safe_execution"
            config = prepare_safe_execution(
                agent,
                thread_id,
                registry=registry,
            )
            # 4. 执行 Agent
            # 保留原有 SafetyMiddleware
            # 安全审查失败时会抛出异常
            stage = "invoke_checkpointed_agent"

            invoke_options = {}

            # 仅在具备可信审批持久化能力时允许中断
            if pending_repository is not None:

                invoke_options["allow_interrupt"] = True

                if environment_context is not None:
                    environment_context = replace(
                        environment_context,
                        memory_approval_user_text=user_text,
                        memory_approval_resume=None,
                    )

            with _approved_input_scope(user_text):

                execution = invoke_checkpointed_agent(
                    agent,
                    {
                        "messages": [
                                        message.model_dump()
                                        for message in pending
                                    ] + [
                                        {
                                            "role": "user",
                                            "content": user_text,
                                        },
                                    ],
                    },
                    config=config,
                    context=environment_context,
                    **invoke_options,
                )

            # 人工审批暂停
            if isinstance(
                    execution,
                    PausedAgentExecution,
            ):

                stage = "persist_waiting_approval"

                if (
                        pending_repository is None
                        or user_id is None
                ):
                    raise RuntimeError(
                        "无法持久化人工审批状态"
                    )

                return persist_waiting_approval(
                    execution,
                    base_config=config,
                    user_id=user_id,
                    pending_repository=pending_repository,
                )

            # 普通 Agent 完成执行
            result, checkpoint = execution

            # 5. 提取当前轮次有效回复

            stage = "extract_final_answer"
            answer = extract_final_answer(
                result
            )

            if not answer:

                # 没有有效回复，不提交安全状态
                return RuntimeResult(

                    status="REVIEW",

                    messages=[
                        "未获得有效的对话回复"
                    ],

                    thread_id=thread_id,
                )

            # 6. 提交安全 Checkpoint
            # 只有 Agent 执行成功，
            # 且未发生安全审查异常，
            # 才允许更新安全指针
            stage = "commit_agent_checkpoint"
            commit_agent_checkpoint(
                agent,
                thread_id,
                checkpoint=checkpoint,
                registry=registry,
            )

        # 离开 with 后自动释放会话锁

    # 7. 安全异常处理

    except (ApprovalResumeConflict, PendingInterruptStorageError):
        raise
    except SafetyGuardException as exc:

        # 保留之前的安全 Checkpoint
        # 不提交本轮状态
        return replace(

            handle_safety_exception(exc),

            thread_id=thread_id,
        )

    except SafetyServiceException as exc:
        return replace(
            handle_safety_service_exception(exc),
            thread_id=thread_id,
        )
    except Exception as exc:
        # 仅记录代码位置与异常类别。异常文本、局部变量及完整 traceback
        # 可能包含用户消息、模型输出或数据库连接信息。
        locations = [
            f"{Path(frame.f_code.co_filename).name}:{line}({frame.f_code.co_name})"
            for frame, line in traceback.walk_tb(exc.__traceback__)
        ]
        cause = exc.__cause__
        cause_locations = [
            f"{Path(frame.f_code.co_filename).name}:{line}({frame.f_code.co_name})"
            for frame, line in traceback.walk_tb(cause.__traceback__)
        ] if cause is not None else []
        logger.warning(
            "Health Agent 执行或状态提交失败：%s stage=%s thread=%s "
            "stack=%s cause=%s cause_stack=%s",
            type(exc).__name__,
            stage,
            thread_id[:8],
            " -> ".join(locations[-8:]) or "-",
            type(cause).__name__ if cause is not None else "-",
            " -> ".join(cause_locations[-8:]) or "-",
        )
        return RuntimeResult(

            status="REVIEW",

            messages=[
                "健康咨询执行或会话状态处理失败"
            ],

            thread_id=thread_id,
        )

    # 8. 提取健康记忆候选

    # 健康记忆是独立的业务过程
    # 保留之前的独立安全审查逻辑
    memory_candidates, memory_messages = (
        extract_memory_candidates(
            user_text
        )
    )

    # 9. 返回业务结果
    return RuntimeResult(

        status="READY",

        data=answer,

        messages=memory_messages,

        memory_candidates=memory_candidates,

        thread_id=thread_id,
    )


def run_weekly_plan(
    request: WeeklyPlanRequest | dict,
    agent=None,
    *,
    environment_context: EnvironmentToolContext | None = None,
) -> RuntimeResult:
    """Weekly Plan Agent 七天计划生成及目标周草稿调整入口。"""

    # 1. 验证业务参数
    try:
        request = WeeklyPlanRequest.model_validate(request)
    except ValidationError:
        return review("计划请求无效，请检查操作、模式、目标周、已确认资料及计划快照")

    try:
        if agent is None:
            from app.agent.weekly_plan_agent import (
                weekly_plan_agent,
            )

            agent = weekly_plan_agent

        # 2. 执行 Agent
        # 中间件负责输入与结构化输出安全审查
        # 生成原有计划请求参数
        payload = request.model_dump(
            mode="json",
            by_alias=True,
        )

        # 读取本轮长期记忆服务
        memory_reader = (

            environment_context.memory_reader

            if environment_context is not None

            else None
        )

        # 构建七天计划长期记忆上下文
        plan_memory = build_plan_memory(
            memory_reader
        )

        # 正式业务请求中，健康限制读取失败时停止生成
        if (
                memory_reader is not None
                and plan_memory["status"] in (
                "unavailable",
                "incomplete_constraints",
        )
        ):
            return review(
                plan_memory["reason"]
            )

        # 将长期记忆注入模型输入
        payload["longTermMemoryContext"] = plan_memory

        # 仅记录状态，不打印用户健康资料
        logger.info(
            "七天计划长期记忆状态：%s",
            plan_memory["status"],
        )

        # 由可信 Runtime 构建计划环境上下文
        plan_environment = build_plan_environment(
            request.week_start_date,
            environment_context,
        )

        # 注入模型输入
        payload["environmentContext"] = plan_environment

        # 记录环境接入状态，不打印用户具体位置
        logger.info(
            "七天计划环境感知状态：%s，数据覆盖：%s",
            plan_environment.get("status"),
            plan_environment.get(
                "coverageStatus",
                "none",
            ),
        )

        # 执行七天健康计划 Agent
        result = agent.invoke({
            "messages": [
                {
                    "role": "user",
                    "content": json.dumps(
                        payload,
                        ensure_ascii=False,
                    ),
                }
            ]
        })

        # 3. 验证结构化数据
        plan = WeeklyPlan.model_validate(
            result["structured_response"]
        )
    except SafetyGuardException as exc:
        return handle_safety_exception(exc)

    except SafetyServiceException as exc:
        return handle_safety_service_exception(exc)


    except Exception as exc:
        # 异常文本可能包含完整画像、目标或模型原文。
        logger.warning("计划生成或结构化解析失败：%s", type(exc).__name__)

        return review("计划生成或结构化解析失败")

    # 4. 确定性业务规则校验
    try:
        rule_result = check_weekly_plan(
            plan,
            mode=request.mode,
            previous_plan=request.previous_plan,
            expected_week_start_date=request.week_start_date,
        )

    except Exception as exc:
        logger.warning("计划业务规则校验异常：%s", type(exc).__name__)

        return review("计划业务规则校验失败")

    if not rule_result.passed:
        return RuntimeResult(
            status="REVIEW",
            messages=rule_result.errors,
        )

    # 5. 转换为 Java 保存 DTO，禁止直接提交内部模型。
    try:
        draft = to_java_draft(plan)
    except (ValueError, KeyError, TypeError):
        return review("计划无法转换为 Java 草稿请求")

    # 返回合格的候选计划
    # Runtime 不直接写数据库，也不确认计划生效
    return RuntimeResult(
        status="READY",
        data=draft,
        messages=rule_result.warnings,
        adjustment_target=(
            request.target_plan.model_dump(
                by_alias=True, mode="json", include={"plan_id", "version", "status"},
            )
            if request.target_plan is not None else None
        ),
    )

# Runtime 统一业务请求入口

def _clarification_history(
    thread_id: str, registry: SafeCheckpointRegistry,
) -> list[ContextMessage]:
    pending = registry.clarifications.get(thread_id)
    if pending is None:
        return []
    safe = registry.get(thread_id)
    anchor = (safe.checkpoint_id, safe.checkpoint_ns) if safe else (None, "")
    if (pending.checkpoint_id, pending.checkpoint_ns) != anchor:
        registry.clarifications.remove(thread_id)
        return []
    return [ContextMessage(role=role, content=text) for role, text in pending.messages]


def _load_intent_history(
    user_text: str,
    thread_id: str | None,
    *,
    agent=None,
    registry: SafeCheckpointRegistry | None = None,
) -> list[ContextMessage]:
    """只向 L2 提供已提交且通过本次组合审查的安全会话窗口。"""
    if thread_id is None:
        return []
    registry = registry if registry is not None else safe_checkpoint_registry
    cache = _request_history.get()
    key = (
        user_text, thread_id, id(agent), id(registry),
        registry.get(thread_id), registry.clarifications.get(thread_id),
    )
    if cache is not None and key in cache:
        return [ContextMessage(role=role, content=text) for role, text in cache[key]]
    context = load_safe_conversation_context(
        thread_id,
        agent=agent,
        registry=registry,
    )
    if not context.loaded:
        # 读取故障与空会话不同，禁止继续分类或执行业务。
        raise RuntimeError("安全历史读取失败")
    history = limit_context_messages(context.messages + _clarification_history(thread_id, registry))
    if history:
        require_context_pass(user_text, history)
    if cache is not None:
        _request_history.set({**cache, key: tuple((m.role, m.content) for m in history)})
    return history


def _save_clarification(
    user_text: str, question: str, history: list[ContextMessage],
    *, thread_id: str, registry: SafeCheckpointRegistry,
) -> None:
    # 不能只凭已审查输入就保存助手的问题；先执行输出审查。
    require_output_pass(json.dumps({
        "history": [message.model_dump() for message in history],
        "current_input": user_text,
    }, ensure_ascii=False), question)
    messages = limit_context_messages(_clarification_history(thread_id, registry) + [
        ContextMessage(role="user", content=user_text),
        ContextMessage(role="assistant", content=question),
    ])
    safe = registry.get(thread_id)
    registry.clarifications.save(thread_id, PendingClarification(
        messages=tuple((message.role, message.content) for message in messages),
        checkpoint_id=safe.checkpoint_id if safe else None,
        checkpoint_ns=safe.checkpoint_ns if safe else "",
    ))


# 健康画像展示
ACTIVITY_LEVEL_LABELS = {

    ActivityLevel.SEDENTARY: "久坐",

    ActivityLevel.LIGHT: "轻度活动",

    ActivityLevel.MODERATE: "中度活动",

    ActivityLevel.ACTIVE: "活跃",

    ActivityLevel.VERY_ACTIVE: "非常活跃",
}


def _escape_profile_text(
    value: str | None,
) -> str:

    if value is None or not value.strip():

        return "未填写"

    # 消除用户数据中的多行Markdown结构
    text = " ".join(value.split())

    # 保留可读文本，不让用户输入形成 HTML 标签或 Markdown 图片。
    entities = {"<": "&lt;", ">": "&gt;"}
    return "".join(
        entities.get(char, "\\" + char) if char in string.punctuation else char
        for char in text
    )


def format_health_profile(
    profile: HealthProfileResponse,
) -> str:

    # 1. 出生年份
    birth_year = (

        str(profile.birth_year)

        if profile.birth_year is not None

        else "未填写"
    )

    # 2. 身高
    height = (

        f"{profile.height_cm:g} cm"

        if profile.height_cm is not None

        else "未填写"
    )

    # 3. 活动水平
    activity_level = ACTIVITY_LEVEL_LABELS.get(

        profile.activity_level,

        "未填写",
    )

    # 4. 作息信息
    sleep_schedule = _escape_profile_text(
        profile.sleep_schedule
    )

    # 5. 健康备注
    health_notes = _escape_profile_text(
        profile.health_notes
    )

    # 6. 时区
    timezone = _escape_profile_text(
        profile.timezone
    )

    # 7. 构造固定格式回复
    return (

        "### 你的健康画像\n\n"

        f"- 出生年份：{birth_year}\n"

        f"- 身高：{height}\n"

        f"- 活动水平：{activity_level}\n"

        f"- 作息习惯：{sleep_schedule}\n"

        f"- 健康备注：{health_notes}\n"

        f"- 所在时区：{timezone}\n\n"

        "以上信息来自你当前保存的健康画像，"
        "如有变化，可以前往健康画像页面更新。"
    )


# 健康画像查询业务
def run_query_profile(

    user_text: str,

    *,

    business_context: BusinessRequestContext | None = None,

) -> RuntimeResult:
    """
    查询当前委托用户的健康画像。

    由Runtime确定性执行，
    不需要调用Health Agent。
    """

    # 1. 检查可信业务上下文
    if business_context is None:

        return review(
            "当前健康画像查询服务暂时不可用。"
        )

    try:

        # 2. 查询Java业务服务
        profile = business_context.get_health_profile()

        # 3. 生成确定性回复
        answer = format_health_profile(profile)

        # 4. 执行输出安全审查
        require_output_pass(
            user_text,
            answer,
        )

        # 5. 返回业务结果
        return RuntimeResult(

            status="READY",

            data=answer,
        )

    # 尚未建立健康画像
    except JavaBusinessNotFoundError:

        return review(
            "你还没有建立健康画像，"
            "请先前往健康画像页面填写相关信息。"
        )

    # 服务认证失败或权限不足
    except (
        JavaBusinessAuthenticationError,
        JavaBusinessAccessDeniedError,
    ):

        return review(
            "当前无法获取你的健康画像授权，"
            "请确认登录状态后重新尝试。"
        )

    # Java或网络服务不可用
    except JavaBusinessUnavailableError:

        return review(
            "健康画像服务暂时不可用，请稍后重试。"
        )

    # Java返回数据不符合业务契约
    except JavaBusinessResponseError:

        return review(
            "暂时无法读取有效的健康画像信息。"
        )

    # 输出安全审查未通过
    except SafetyGuardException as exc:

        return handle_safety_exception(exc)

    # 安全服务不可用
    except SafetyServiceException as exc:

        return handle_safety_service_exception(exc)

    # 其他已知业务客户端异常
    except JavaBusinessClientError as exc:

        logger.warning(
            "健康画像查询失败：%s",
            type(exc).__name__,
        )

        return review(
            "健康画像查询失败，请稍后重试。"
        )

    # 未知异常
    except Exception as exc:

        logger.warning(
            "健康画像业务执行异常：%s",
            type(exc).__name__,
        )

        return review(
            "当前健康画像查询暂时无法完成。"
        )

def run_request(
    user_text: str,
    *,
    thread_id: str | None = None,
    plan_request: WeeklyPlanRequest | dict | None = None,
    health_agent=None,
    weekly_plan_agent=None,
    registry: SafeCheckpointRegistry | None = None,
    business_context: BusinessRequestContext | None = None,
    pending_repository: PendingInterruptRepository | None = None,
) -> RuntimeResult:
    """串行处理同一会话：安全历史、分类、路由、执行和安全指针提交。"""
    has_thread = thread_id is not None
    try:
        config = build_thread_config(thread_id if has_thread else create_thread_id())
        thread_id = config["configurable"]["thread_id"]
    except ValueError:
        return review("无效的会话标识。")

    try:
        # Loader / Chat 使用同一 RLock，重入不会提前释放外层保护。
        with get_session_lock(thread_id), _context_review_scope(), _intent_history_scope():
            result = _run_request_locked(
                user_text,
                thread_id=thread_id,
                history_thread_id=thread_id if has_thread else None,
                plan_request=plan_request,
                health_agent=health_agent,
                weekly_plan_agent=weekly_plan_agent,
                registry=(
                    registry
                    if registry is not None
                    else safe_checkpoint_registry
                ),
                business_context=business_context,
                pending_repository=pending_repository,
            )
    except (ApprovalResumeConflict, PendingInterruptStorageError):
        raise
    except SafetyGuardException as exc:
        result = handle_safety_exception(exc)
    except SafetyServiceException as exc:
        result = handle_safety_service_exception(exc)
    except Exception as exc:
        logger.warning("会话执行失败：%s", type(exc).__name__)
        result = review("会话处理失败，请稍后重试。")
    return replace(result, thread_id=thread_id)


def _run_request_locked(
    user_text: str,
    *,
    thread_id: str,
    history_thread_id: str | None,
    registry: SafeCheckpointRegistry,
    plan_request: WeeklyPlanRequest | dict | None = None,
    health_agent=None,
    weekly_plan_agent=None,
    business_context: BusinessRequestContext | None = None,
    pending_repository: PendingInterruptRepository | None = None,
) -> RuntimeResult:
    """
    HealthPilot AI 统一业务入口。

    执行流程：

    1. 输入合法性校验
    2. 输入安全审查
    3. 多层意图识别
    4. 业务路由
    5. 业务执行
    6. 返回统一运行结果

    plan_request 必须由可信业务层根据本次用户请求
    和已确认的健康资料构造。

    Agent 参数用于内部依赖注入及测试，
    不应由外部 API 客户端控制。
    """


    # 1. 输入合法性校验

    user_text = user_text.strip()

    if not user_text:
        return review(
            "请输入你想咨询的健康问题。"
        )

    if len(user_text) > 12000:
        return review(
            "请适当缩短输入内容后重新发送。"
        )

    # 待审批会话不允许进入新的业务路由
    if pending_repository is not None:

        if business_context is None:
            return review(
                "缺少可信的业务认证上下文。"
            )

        pending_result = load_pending_approval_result(
            health_agent,
            thread_id=thread_id,
            user_id=business_context.user_id,
            registry=registry,
            pending_repository=pending_repository,
            user_text=user_text,
        )

        if pending_result is not None:
            return pending_result

    # 2. 入口输入安全审查

    try:

        # 在意图识别之前执行安全审查
        require_input_pass(user_text)

    except SafetyGuardException as exc:

        # 用户输入未通过安全审查
        return handle_safety_exception(exc)

    except SafetyServiceException as exc:

        # 安全服务调用失败
        return handle_safety_service_exception(exc)

    except Exception as exc:

        # 意外异常时仍然禁止继续执行
        logger.warning(
            "入口安全审查异常：%s",
            type(exc).__name__,
        )

        return handle_safety_service_exception(
            SafetyServiceException(stage="input")
        )


    # 3. 意图识别及业务路由
    classification_history = None

    def load_history():
        nonlocal classification_history
        if classification_history is None:
            classification_history = _load_intent_history(
                user_text, history_thread_id, agent=health_agent, registry=registry,
            )
        return classification_history

    try:

        # L1 规则匹配 + L2 小模型语义识别
        intent_result = resolve_intent(
            user_text,
            history_loader=load_history,
        )

        # 将意图转换为业务执行目标
        route = route_intent(
            intent_result
        )

    except SafetyGuardException as exc:
        return handle_safety_exception(exc)
    except SafetyServiceException as exc:
        return handle_safety_service_exception(exc)
    except Exception as exc:

        logger.warning(
            "意图识别或路由异常：%s",
            type(exc).__name__,
        )

        return review(
            "暂时无法识别你的请求，请稍后重试。"
        )

    # 获取最终业务目标
    target = route.target

    # 取消或切换到其他业务后清除旧澄清；咨询失败和分类服务异常保留以便重试。
    if target not in {
        RouteTarget.HEALTH_AGENT, RouteTarget.CLARIFICATION, RouteTarget.SERVICE_ERROR,
    }:
        registry.clarifications.remove(thread_id)

    # 4. 健康咨询业务

    if target == RouteTarget.HEALTH_AGENT or (
        target == RouteTarget.UPDATE_HEALTH_INFO and pending_repository is not None
    ):

        # 当前用户文本已经通过安全审查
        # 仅在此次执行范围内允许复用
        with _approved_input_scope(user_text):
            result = run_health_chat(
                user_text,
                agent=health_agent,
                thread_id=thread_id,
                registry=registry,
                environment_context=(
                    business_context.make_environment_context()
                    if business_context is not None
                    else None
                ),

                # 新增：待审批 Repository
                pending_repository=pending_repository,

                # 新增：可信用户身份
                user_id=(
                    business_context.user_id
                    if business_context is not None
                    else None
                ),
            )

        # 保留原有运行结果，增加路由信息
        return replace(
            result,
            route=route,
        )

    # 5. 健康计划生成及调整业务

    if target in {
        RouteTarget.GENERATE_PLAN,
        RouteTarget.ADJUST_PLAN,
    }:

        if plan_request is None and target == RouteTarget.GENERATE_PLAN:
            if business_context is None:
                return replace(review("暂时无法获取健康资料，请确认登录状态后重试。"), route=route)
            try:
                plan_request = build_plan_request(user_text, business_context)
            except PlanPreparationError as exc:
                return replace(review(str(exc)), route=route)

        if plan_request is None:
            return replace(review("调整计划需要先提供目标周草稿及版本。"), route=route)

        # 验证可信业务层提供的计划请求
        try:

            validated_request = (
                WeeklyPlanRequest.model_validate(
                    plan_request
                )
            )

        except ValidationError:

            return RuntimeResult(
                status="REVIEW",
                messages=[
                    "计划请求参数不完整或无效。"
                ],
                route=route,
            )

        # 自然语言路由与可信业务层的操作必须一致，不能推测或重写操作。
        expected_operation = (
            PlanOperation.ADJUST if target == RouteTarget.ADJUST_PLAN
            else PlanOperation.GENERATE
        )
        if validated_request.operation != expected_operation:

            return RuntimeResult(
                status="REVIEW",
                messages=[
                    "计划操作与请求意图不一致；调整需要明确提供目标周草稿及版本。"
                ],
                route=route,
            )

        # 不复用原始用户文本的安全审查结果
        # Weekly Plan Agent 接收的是完整请求 JSON
        # 仍由 SafetyMiddleware 重新审查
        result = run_weekly_plan(
            validated_request,
            agent=weekly_plan_agent,
            environment_context=(
                business_context.make_environment_context()
                if business_context is not None
                else None
            ),
        )

        return replace(
            result,
            route=route,
        )


    # 6. 固定业务响应

    if target in {
        RouteTarget.GREETING,
        RouteTarget.NO_ACTION,
    }:
        return RuntimeResult(
            status="READY",
            data=route.message,
            route=route,
        )

    # 6.1 非健康领域轻量问答

    if target == RouteTarget.OUT_OF_SCOPE:
        # 复用本次请求已经通过的输入安全审查
        with _approved_input_scope(user_text):
            result = run_out_of_scope(
                user_text,
                model=general_model,
                fallback_message=route.message,
            )

        # 保留原有路由结果
        return replace(
            result,
            route=route,
        )

    # 7. 澄清问答独立保存，不推进 Agent 的安全指针。
    if target == RouteTarget.CLARIFICATION:
        question = route.message or "请补充你希望咨询的健康问题。"
        _save_clarification(
            user_text, question, load_history(), thread_id=thread_id, registry=registry,
        )
        return RuntimeResult(status="REVIEW", messages=[question], route=route)

    if target == RouteTarget.SERVICE_ERROR:

        return RuntimeResult(
            status="REVIEW",
            messages=[
                route.message
                or "当前请求需要进一步处理。"
            ],
            route=route,
        )

    # 8. 查询健康画像

    if target == RouteTarget.QUERY_PROFILE:
        result = run_query_profile(

            user_text,

            business_context=business_context,
        )

        return replace(

            result,

            route=route,
        )

    # 9. 暂未接入的业务

    if target in {
        RouteTarget.QUERY_PLAN,
        RouteTarget.UPDATE_HEALTH_INFO,
        RouteTarget.WEEKLY_REVIEW,
    }:
        return RuntimeResult(
            status="REVIEW",
            messages=[
                "该业务已完成意图识别，"
                "业务服务暂未接入。"
            ],
            route=route,
        )

    # 9. 未知路由安全兜底

    return RuntimeResult(
        status="REVIEW",
        messages=[
            "暂时无法处理该业务请求。"
        ],
        route=route,
    )

def persist_waiting_approval(
    paused: PausedAgentExecution,
    *,
    base_config: dict,
    user_id: int,
    pending_repository: PendingInterruptRepository,
) -> RuntimeResult:
    """
    持久化本轮人工审批状态。

    调用方必须持有会话执行锁。
    """

    # 1. 获取本轮运行起点
    base = base_config["configurable"]

    base_checkpoint_id = base.get(
        "checkpoint_id"
    )

    base_checkpoint_ns = base.get("checkpoint_ns", "")

    # 2. 构造待审批数据库记录
    record = PendingInterruptRecord(
        thread_id=paused.thread_id,

        proposal_id=(
            paused.payload.approval_request.proposal_id
        ),

        interrupt_id=paused.interrupt_id,

        checkpoint_id=paused.checkpoint_id,

        checkpoint_ns=paused.checkpoint_ns,

        base_checkpoint_id=base_checkpoint_id,

        base_checkpoint_ns=base_checkpoint_ns,

        proposal_payload=paused.payload.model_dump(
            mode="json",
            by_alias=True,
        ),

        status=InterruptStatus.WAITING_DECISION,
    )

    # 3. 先完成数据库持久化
    pending_repository.save_waiting(
        record=record,
        user_id=user_id,
    )

    # 4. 持久化成功后才能向上层返回审批申请
    return waiting_approval(
        paused.thread_id,
        paused.payload,
    )

def load_pending_approval_result(
    agent,
    *,
    thread_id: str,
    user_id: int,
    registry: SafeCheckpointRegistry,
    pending_repository: PendingInterruptRepository,
    user_text: str,
) -> RuntimeResult | None:
    """
    检查当前会话是否存在未处理的人工审批。

    不执行模型，不生成新的审批申请。
    """

    # 1. 读取待审批记录
    record = pending_repository.get(
        thread_id=thread_id,
        user_id=user_id,
    )

    if record is None:
        base_config = registry.build_safe_config(thread_id) or build_thread_config(thread_id)
        try:
            paused = find_unregistered_approval(agent, thread_id=thread_id, base_config=base_config)
        except Exception as exc:
            raise PendingInterruptStorageError("无法核对未登记的审批状态") from exc
        if paused is None:
            return None
        if paused.user_text != user_text:
            raise ApprovalResumeConflict("请使用发起审批时的原始消息重试")

        try:
            require_input_pass(user_text)
            if registry.exists(thread_id) or _clarification_history(thread_id, registry):
                _load_intent_history(user_text, thread_id, agent=agent, registry=registry)
            memory = paused.payload.approval_request.memory_change.memory
            require_output_pass(user_text, memory.model_dump_json(by_alias=True))
        except (SafetyGuardException, SafetyServiceException) as exc:
            raise PendingInterruptStorageError("未登记的审批暂未通过重新审查") from exc
        return persist_waiting_approval(
            paused, base_config=base_config, user_id=user_id, pending_repository=pending_repository,
        )

    # 2. 正在恢复或者等待恢复确认
    if record.status != InterruptStatus.WAITING_DECISION:

        raise ApprovalResumeConflict("当前会话正在处理审批结果")

    # 3. 检查暂停前的安全执行起点
    current_safe = registry.get(thread_id)

    if current_safe is None:

        if record.base_checkpoint_id is not None:

            raise RuntimeError(
                "待审批状态缺少原安全 Checkpoint"
            )

    else:

        if (
            current_safe.checkpoint_id
            != record.base_checkpoint_id
            or current_safe.checkpoint_ns
            != record.base_checkpoint_ns
        ):

            raise RuntimeError(
                "待审批会话的安全指针发生变化"
            )

    # 4. 重新读取实际物理状态
    paused = read_paused_checkpoint(
        agent,
        thread_id=thread_id,
        checkpoint_id=record.checkpoint_id,
        checkpoint_ns=record.checkpoint_ns,
        interrupt_id=record.interrupt_id,
    )
    if paused.user_text != user_text:
        raise ApprovalResumeConflict("请先处理当前会话的审批")

    # 5. 检查数据库审批内容
    stored_payload = ApprovalInterruptPayload.model_validate(
        record.proposal_payload
    )

    if (
        stored_payload != paused.payload
        or record.proposal_id
        != paused.payload.approval_request.proposal_id
    ):

        raise RuntimeError(
            "待审批记录与 Checkpoint 内容不一致"
        )

    # 6. 返回原有审批申请
    return waiting_approval(
        thread_id,
        paused.payload,
    )

def build_resume_response(
    request: AgentResumeRequest,
    response: ChatResponse,
) -> AgentResumeResponse:

    return AgentResumeResponse.model_validate({
        "proposalId": request.proposal_id,
        "decisionId": request.decision_id,
        "decisionVersion": request.decision_version,
        "response": response.model_dump(mode="json"),
    })

def resume_memory_approval(
    request: AgentResumeRequest,
    *,
    user_id: int,
    agent,
    registry: SafeCheckpointRegistry,
    pending_repository: PendingInterruptRepository,
    business_context: BusinessRequestContext,
) -> AgentResumeResponse:

    thread_id = request.thread_id
    decision_id = int(request.decision_id)

    decision_result = request.to_decision_result()
    if business_context.user_id != user_id:
        raise ApprovalResumeConflict("审批恢复身份不匹配")

    # 1. 同一会话内串行执行
    with get_session_lock(thread_id):

        record = pending_repository.get(
            thread_id=thread_id,
            user_id=user_id,
        )

        if record is None:
            raise ApprovalResumeConflict(
                "不存在待恢复的审批"
            )

        if record.proposal_id != request.proposal_id:
            raise ApprovalResumeConflict(
                "审批申请不匹配"
            )

        # 2. 已完成时直接返回持久化结果
        if record.status == "COMPLETED":

            if (
                record.decision_id != decision_id
                or record.decision_version
                != request.decision_version
                or record.decision_result != decision_result
            ):
                raise ApprovalResumeConflict(
                    "审批结果不一致"
                )

            safe = registry.get(thread_id)

            if (
                safe is None
                or safe.checkpoint_id
                != record.completed_checkpoint_id
            ):
                raise ApprovalResumeConflict(
                    "已完成审批的安全指针不一致"
                )

            response = ChatResponse.model_validate(
                record.resume_response
            )

            return build_resume_response(
                request,
                response,
            )

        # 3. 验证恢复前的安全指针
        safe = registry.get(thread_id)

        actual_base_id = (
            safe.checkpoint_id if safe else None
        )

        actual_base_ns = (
            safe.checkpoint_ns if safe else ""
        )

        if (
            actual_base_id != record.base_checkpoint_id
            or actual_base_ns
            != (record.base_checkpoint_ns or "")
        ):
            raise ApprovalResumeConflict(
                "审批期间安全状态发生变化"
            )

        # 4. 读取原始中断快照
        paused = read_paused_checkpoint(
            agent,
            thread_id=thread_id,
            checkpoint_id=record.checkpoint_id,
            checkpoint_ns=record.checkpoint_ns,
            interrupt_id=record.interrupt_id,
        )

        payload = ApprovalInterruptPayload.model_validate(
            paused.payload
        )

        stored_payload = (
            ApprovalInterruptPayload.model_validate(
                record.proposal_payload
            )
        )

        if payload != stored_payload:
            raise ApprovalResumeConflict(
                "中断内容与待审批记录不一致"
            )

        if (
            payload.approval_request.proposal_id
            != request.proposal_id
        ):
            raise ApprovalResumeConflict(
                "中断审批标识不匹配"
            )

        target = payload.approval_request.memory_change
        reference = request.result_reference
        if reference is not None and (
            (target.target_id is None and reference.version != 0)
            or (
                target.target_id is not None
                and (reference.memory_id != target.target_id
                     or reference.version != target.target_version + 1)
            )
        ):
            raise ApprovalResumeConflict("记忆执行结果与审批目标不匹配")

        # 5. 构建精确的恢复配置
        config = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_id": record.checkpoint_id,
                "checkpoint_ns": record.checkpoint_ns,
            }
        }

        user_text = paused.user_text

        # 6. 持久化可信审批结果
        pending_repository.begin_resume(
            thread_id=thread_id,
            user_id=user_id,
            proposal_id=request.proposal_id,
            decision_id=decision_id,
            decision_version=request.decision_version,
            decision_result=decision_result,
        )

        # 7. 构造本次恢复执行上下文
        resume_context = MemoryApprovalResumeContext(
            payload=payload,
            decision=request,
            delivered=Event(),
        )

        environment_context = replace(
            business_context.make_environment_context(),
            memory_approval_user_text=user_text,
            memory_approval_resume=resume_context,
        )

        # 8. 审查原始输入并恢复 Agent
        require_input_pass(user_text)

        with _approved_input_scope(user_text):

            result, checkpoint = invoke_checkpointed_agent(
                agent,

                Command(
                    resume={
                        record.interrupt_id:
                            request.model_dump(
                                mode="json",
                                by_alias=True,
                            )
                    }
                ),

                config=config,
                context=environment_context,
                allow_interrupt=False,
            )

        # 9. 确认审批结果确实交付给中间件
        if not resume_context.delivered.is_set():
            raise ApprovalResumeConflict(
                "Agent 未确认接收审批结果"
            )

        # 10. 提取最终回复
        answer = extract_final_answer(result)

        if not answer:
            raise ApprovalResumeConflict(
                "没有获得有效的审批恢复回复"
            )

        # 恢复后的最终输出必须重新通过安全审查
        require_output_pass(user_text, answer)

        # 11. 验证本次恢复产生的安全快照
        completed_checkpoint = validate_completed_checkpoint(
            agent,
            thread_id,
            checkpoint=checkpoint,
        )

        # 12. 构造最终响应
        response = ChatResponse(
            status="READY",
            thread_id=thread_id,
            intent="HEALTH_CHAT",
            data=answer,
            messages=[],
            memory_candidates=[],
            adjustment_target=None,
        )

        resume_response = build_resume_response(
            request,
            response,
        )

        # 13. 原子提交安全指针和恢复结果
        pending_repository.complete_resume(
            thread_id=thread_id,
            user_id=user_id,
            proposal_id=request.proposal_id,
            decision_id=decision_id,
            decision_version=request.decision_version,
            completed_checkpoint=completed_checkpoint,
            resume_response=response.model_dump(mode="json"),
        )

        return resume_response

def acknowledge_memory_approval(
    request: AgentResumeAckRequest,
    *,
    user_id: int,
    pending_repository: PendingInterruptRepository,
) -> None:

    with get_session_lock(request.thread_id):

        record = pending_repository.get(
            thread_id=request.thread_id,
            user_id=user_id,
        )

        # 已经清理，允许重复 ACK
        if record is None:
            return

        if (
            record.status != "COMPLETED"
            or record.proposal_id != request.proposal_id
            or record.decision_id != int(request.decision_id)
            or record.decision_version
                != request.decision_version
        ):
            raise ApprovalResumeConflict(
                "审批确认状态不匹配"
            )

        deleted = pending_repository.acknowledge_completion(
            thread_id=request.thread_id,
            user_id=user_id,
            proposal_id=request.proposal_id,
            decision_id=int(request.decision_id),
            decision_version=request.decision_version,
        )

        if not deleted:
            raise ApprovalResumeConflict(
                "审批确认失败"
            )
