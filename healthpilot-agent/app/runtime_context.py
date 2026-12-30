import logging

from app.services.long_term_memory import RequestMemoryReader

from dataclasses import dataclass, field

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)

from threading import Event

from app.schemas.agent_approval import (
    AgentResumeRequest,
    ApprovalInterruptPayload,
)

from app.infrastructure.java_business_client import (
    JavaBusinessClient,
    JavaBusinessClientError,
)

from app.schemas.health_goal import HealthGoalResponse
from app.schemas.health_profile import (
    HealthProfileResponse,
)

from app.schemas.user_location import (
    UserLocationResponse,
)

from threading import Lock
from typing import Any, Callable, Literal

from app.services.environment_service import (
    EnvironmentService,
)

from app.schemas.environment import (
    LocationInfo,
)

logger = logging.getLogger(__name__)


# 1. 用户所在地查询状态
LocationStatus = Literal[
    "available",
    "location_required",
    "location_invalid",
    "location_unavailable",
]


@dataclass(frozen=True)
class LocationResolution:
    """请求级所在地查询结果。"""

    status: LocationStatus

    location: LocationInfo | None = field(
        default=None,
        repr=False,
    )


class RequestLocationResolver:
    """
    单次 Agent 请求的所在地解析器。

    首次使用时查询 Java 服务，
    后续工具调用复用本轮查询结果。
    """

    def __init__(
        self,
        loader: Callable[[], UserLocationResponse],
    ) -> None:

        self._loader = loader

        self._lock = Lock()

        self._result: LocationResolution | None = None

    # 1. 获取所在地
    def resolve(self) -> LocationResolution:

        with self._lock:

            # 已经查询过，直接复用
            if self._result is not None:

                return self._result

            # 首次查询
            self._result = self._load()

            return self._result

    # 2. 实际访问 Java
    def _load(self) -> LocationResolution:

        try:

            response = self._loader()

            # 尚未设置所在地
            if not response.configured:

                return LocationResolution(
                    status="location_required",
                )

            # 用户原有所在地已经失效
            if not response.available:

                return LocationResolution(
                    status="location_invalid",
                )

            # 转换为标准环境位置
            location = response.to_location_info()

            if location is None:

                return LocationResolution(
                    status="location_unavailable",
                )

            return LocationResolution(
                status="available",
                location=location,
            )

        except JavaBusinessClientError as exc:

            # 只记录异常类型，不输出凭证和所在地
            logger.warning(
                "用户所在地查询失败: %s",
                type(exc).__name__,
            )

            return LocationResolution(
                status="location_unavailable",
            )



class EnvironmentToolBudget:
    """单次 Agent 请求的环境工具调用预算。"""

    def __init__(self) -> None:

        self._lock = Lock()

        self._remaining = {
            "environment": 3,
            "search": 1,
            "memory_approval": 1,
        }

    def claim(
        self,
        kind: str,
    ) -> bool:

        with self._lock:

            remaining = self._remaining.get(
                kind,
                0,
            )

            if remaining <= 0:
                return False

            self._remaining[kind] = (
                remaining - 1
            )

            return True


@dataclass(frozen=True)
class MemoryApprovalResumeContext:
    """由可信 Runtime 构造的审批恢复上下文。"""

    # 原来暂停时持久化的审批数据
    payload: ApprovalInterruptPayload = field(
        repr=False,
    )

    # Java 已经完成的审批结果
    decision: AgentResumeRequest = field(
        repr=False,
    )

    # 审批结果是否已交付给原工具调用
    delivered: Event = field(
        default_factory=Event,
        repr=False,
        compare=False,
    )

@dataclass(frozen=True)
class EnvironmentToolContext:
    """注入 Agent 的请求级环境上下文。"""

    # 应用级共享服务
    service: Any = field(
        default=None,
        repr=False,
    )

    # 可信业务层提供的已确认所在区域
    location: LocationInfo | None = field(
        default=None,
        repr=False,
    )

    # 本轮可信用户原始输入
    memory_approval_user_text: str | None = field(
        default=None,
        repr=False,
    )

    # 人工审批恢复上下文
    memory_approval_resume: MemoryApprovalResumeContext | None = field(
        default=None,
        repr=False,
    )

    # 每次 Agent 请求独立的工具调用预算
    budget: Any = field(
        default_factory=EnvironmentToolBudget,
        repr=False,
    )

    # 本轮所在地惰性加载器
    location_resolver: RequestLocationResolver | None = field(
        default=None,
        repr=False,
    )

    # 本次请求独立的长期记忆读取服务
    memory_reader: RequestMemoryReader | None = field(
        default=None,
        repr=False,
    )

    # 获取本轮可信所在地
    def resolve_location(self) -> LocationResolution:

        # 内部调用或测试已经显式提供位置
        if self.location is not None:

            return LocationResolution(
                status="available",
                location=self.location,
            )

        # 没有可用的查询组件
        if self.location_resolver is None:

            return LocationResolution(
                status="location_required",
            )

        # 惰性查询所在地
        return self.location_resolver.resolve()


@dataclass(frozen=True)
class BusinessRequestContext:
    """
    当前请求的可信业务上下文。

    仅供Runtime和受控业务工具使用，
    不允许传入模型或持久化到Checkpoint。
    """

    # 当前请求的可信身份与授权凭证
    auth_context: AuthenticatedContext = field(
        repr=False,
    )

    # 应用级共享Java业务客户端
    java_client: JavaBusinessClient = field(
        repr=False,
    )

    # 应用级共享环境服务
    environment_service: EnvironmentService | None = field(
        default=None,
        repr=False,
    )

    # 用户已经确认的所在区域
    location: LocationInfo | None = field(
        default=None,
        repr=False,
    )

    def make_environment_context(
            self,
    ) -> EnvironmentToolContext:
        location_resolver = None

        # 1. 构造惰性所在地解析器
        if (
                self.environment_service is not None
                and self.location is None
        ):
            location_resolver = RequestLocationResolver(
                loader=self.get_user_location,
            )

        # 2. 构造本轮长期记忆读取服务
        memory_reader = RequestMemoryReader(
            java_client=self.java_client,
            auth_context=self.auth_context,
        )

        # 3. 构造Agent运行上下文
        return EnvironmentToolContext(

            service=self.environment_service,

            location=self.location,

            location_resolver=location_resolver,

            memory_reader=memory_reader,
        )


    @property
    def user_id(self) -> int:

        return self.auth_context.user_id


    def get_health_profile(
        self,
    ) -> HealthProfileResponse:

        return self.java_client.get_health_profile(
            self.auth_context
        )

    def get_health_goals(self) -> list[HealthGoalResponse]:
        return self.java_client.get_health_goals(self.auth_context)

    def get_user_location(
        self,
    ) -> UserLocationResponse:

        return self.java_client.get_user_location(
            self.auth_context
        )
