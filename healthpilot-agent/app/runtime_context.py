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
