import logging
from dataclasses import dataclass, field, replace
from typing import Any

from app.guardrails.llm_guard import (
    check_output,
    guarded_call,
)
from app.guardrails.plan_guard import (
    check_weekly_plan,
)
from app.schemas.health_plan import PlanOperation, WeeklyPlan, WeeklyPlanRequest, to_java_draft
from pydantic import ValidationError
from app.agent.health_agent import extract_health_memory

from app.middleware.safety_middleware import (
    SafetyGuardException,
    SafetyServiceException,
    require_input_pass,
    _approved_input_scope,
)
from app.guardrails.safety_response import (
    resolve_safety_response,
    resolve_service_failure,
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

logger = logging.getLogger(__name__)


@dataclass
class RuntimeResult:
    """统一运行结果。"""

    status: str
    data: Any = None
    messages: list[str] = field(default_factory=list)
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


def review(reason: str) -> RuntimeResult:
    """构造需要进一步处理的结果。"""

    return RuntimeResult(
        status="REVIEW",
        messages=[reason],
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


def run_health_chat(
    user_text: str,
    agent=None,
) -> RuntimeResult:
    """Health Agent 自然对话入口。"""

    try:
        if agent is None:
            from app.agent.health_agent import (
                health_agent,
            )

            agent = health_agent

        # 1. 执行 Agent
        # 输入、输出审查均由 SafetyMiddleware 完成
        result = agent.invoke({
            "messages": [
                {
                    "role": "user",
                    "content": user_text,
                }
            ]
        })

        # 2. 提取最终回复
        answer = extract_final_answer(result)

        if not answer:
            return review("未获得有效的对话回复")


    except SafetyGuardException as exc:
        return handle_safety_exception(exc)


    except SafetyServiceException as exc:
        return handle_safety_service_exception(exc)

    except Exception:
        logger.exception("Health Agent 执行异常")

        return review("Health Agent 执行异常")

    # 3. 提取候选健康记忆
    memory_candidates, memory_messages = (
        extract_memory_candidates(user_text)
    )

    # 4. 返回已经通过审查的回复
    return RuntimeResult(
        status="READY",
        data=answer,
        messages=memory_messages,
        memory_candidates=memory_candidates,
    )


def run_weekly_plan(
    request: WeeklyPlanRequest | dict,
    agent=None,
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
        result = agent.invoke({
            "messages": [
                {
                    "role": "user",
                    "content": request.model_dump_json(by_alias=True),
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


    except Exception:
        logger.exception("计划生成或结构化解析失败")

        return review("计划生成或结构化解析失败")

    # 4. 确定性业务规则校验
    try:
        rule_result = check_weekly_plan(
            plan,
            mode=request.mode,
            previous_plan=request.previous_plan,
            expected_week_start_date=request.week_start_date,
        )

    except Exception:
        logger.exception("计划业务规则校验异常")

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

def run_request(
    user_text: str,
    *,
    plan_request: WeeklyPlanRequest | dict | None = None,
    health_agent=None,
    weekly_plan_agent=None,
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

    # ======================================
    # 1. 输入合法性校验
    # ======================================

    user_text = user_text.strip()

    if not user_text:
        return review(
            "请输入你想咨询的健康问题。"
        )

    if len(user_text) > 12000:
        return review(
            "请适当缩短输入内容后重新发送。"
        )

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

    try:

        # L1 规则匹配 + L2 小模型语义识别
        intent_result = resolve_intent(
            user_text
        )

        # 将意图转换为业务执行目标
        route = route_intent(
            intent_result
        )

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

    # 4. 健康咨询业务

    if target == RouteTarget.HEALTH_AGENT:

        # 当前用户文本已经通过安全审查
        # 仅在此次执行范围内允许复用
        with _approved_input_scope(user_text):

            result = run_health_chat(
                user_text,
                agent=health_agent,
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

        # 意图识别成功不代表业务参数完整
        if plan_request is None:

            return RuntimeResult(
                status="REVIEW",
                messages=[
                    "需要先获取已确认的健康资料"
                    "及完整的计划请求参数。"
                ],
                route=route,
            )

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
        )

        return replace(
            result,
            route=route,
        )


    # 6. 固定业务响应

    if target in {
        RouteTarget.GREETING,
        RouteTarget.OUT_OF_SCOPE,
        RouteTarget.NO_ACTION,
    }:

        # 不调用任何业务 Agent
        return RuntimeResult(
            status="READY",
            data=route.message,
            route=route,
        )

    # 7. 澄清及服务异常

    if target in {
        RouteTarget.CLARIFICATION,
        RouteTarget.SERVICE_ERROR,
    }:

        return RuntimeResult(
            status="REVIEW",
            messages=[
                route.message
                or "当前请求需要进一步处理。"
            ],
            route=route,
        )

    # 8. 暂未接入的业务

    if target in {
        RouteTarget.QUERY_PLAN,
        RouteTarget.QUERY_PROFILE,
        RouteTarget.UPDATE_HEALTH_INFO,
        RouteTarget.WEEKLY_REVIEW,
    }:

        # 后续接入 Java API 和业务 Tools
        # 目前不伪造查询结果，也不直接修改数据库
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
