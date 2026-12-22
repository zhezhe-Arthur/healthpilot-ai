from dataclasses import dataclass, field

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)

from app.infrastructure.java_business_client import (
    JavaBusinessClient,
)

from app.schemas.health_goal import HealthGoalResponse
from app.schemas.health_profile import (
    HealthProfileResponse,
)

from threading import Lock
from typing import Any

from app.services.environment_service import (
    EnvironmentService,
)

from app.schemas.environment import (
    LocationInfo,
)

class EnvironmentToolBudget:
    """单次 Agent 请求的环境工具调用预算。"""

    def __init__(self) -> None:

        self._lock = Lock()

        self._remaining = {
            "environment": 3,
            "search": 1,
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

    # 每次 Agent 请求独立的工具调用预算
    budget: Any = field(
        default_factory=EnvironmentToolBudget,
        repr=False,
    )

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
        return EnvironmentToolContext(

            service=self.environment_service,

            location=self.location,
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
