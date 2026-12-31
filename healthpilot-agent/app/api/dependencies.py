
from typing import Annotated

from fastapi import Depends, HTTPException

from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
    ServiceAuthenticationError,
)

from app.infrastructure.replay_protection import (
    authenticate_service_request,
)

from app.infrastructure.rate_limiter import (
    enforce_chat_rate_limit,
)



# 1. HTTP Bearer认证方案
bearer_scheme = HTTPBearer(

    # 不使用FastAPI默认认证异常
    # 由我们自己统一处理认证失败
    auto_error=False,

    scheme_name="ServiceJWT",

    description="Java签发的RS256服务JWT",
)


# 2. 服务身份认证依赖
def _authenticate_service(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> AuthenticatedContext:
    """
    提取并验证Java服务JWT。

    1. 提取Authorization请求头。
    2. 验证Bearer认证方式。
    3. 验证JWT签名和声明。
    4. Redis防重放。
    5. 返回可信用户身份。
    """

    # 请求未携带合法的认证凭证
    if credentials is None:

        raise ServiceAuthenticationError(
            "缺少服务认证凭证"
        )

    # 只允许Bearer认证
    if credentials.scheme.lower() != "bearer":

        raise ServiceAuthenticationError(
            "服务认证方式不合法"
        )

    # 获取JWT
    token = credentials.credentials

    # 执行完整服务认证
    return authenticate_service_request(
        token
    )

def require_service_auth(
    context: Annotated[AuthenticatedContext, Depends(_authenticate_service)],
) -> AuthenticatedContext:
    if context.purpose is not None:
        raise HTTPException(status_code=403, detail="服务凭证用途不匹配")
    return context


def require_scheduled_environment_access(
    context: Annotated[AuthenticatedContext, Depends(_authenticate_service)],
) -> AuthenticatedContext:
    if context.purpose != "scheduled_environment":
        raise HTTPException(status_code=403, detail="需要后台环境查询凭证")
    return context

# 3. Chat接口安全依赖

def require_chat_access(
    context: Annotated[
        AuthenticatedContext,
        Depends(require_service_auth),
    ],
) -> AuthenticatedContext:
    """
    Chat接口的安全访问控制。

    1. 服务JWT认证。
    2. Redis防重放。
    3. 用户级限流。
    4. 全局限流。
    """

    # 用户ID必须来自认证上下文
    enforce_chat_rate_limit(
        context.user_id
    )

    # 将可信身份传递给业务接口
    return context
