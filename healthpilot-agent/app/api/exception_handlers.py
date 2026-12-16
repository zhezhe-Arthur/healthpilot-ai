
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.infrastructure.rate_limiter import (
    RateLimitExceededError,
    RateLimiterUnavailableError,
)

from app.infrastructure.thread_ownership import (
    ThreadAccessDeniedError,
    ThreadOwnershipUnavailableError,
)

from app.infrastructure.service_auth import (
    ServiceAuthenticationError,
    ServiceAuthConfigurationError,
)

from app.infrastructure.replay_protection import (
    ReplayProtectionUnavailableError,
)


# 1. 请求超过限流额度
async def rate_limit_exception_handler(
    request: Request,
    exc: RateLimitExceededError,
) -> JSONResponse:

    return JSONResponse(
        status_code=429,

        headers={
            "Retry-After": str(
                exc.result.retry_after
            ),
        },

        content={
            "code": "RATE_LIMIT_EXCEEDED",
            "message": "请求过于频繁，请稍后重试",
            "scope": exc.scope,
            "limit": exc.result.limit,
            "remaining": exc.result.remaining,
            "retry_after": exc.result.retry_after,
        },
    )


# 2. 限流服务不可用
async def rate_limiter_unavailable_handler(
    request: Request,
    exc: RateLimiterUnavailableError,
) -> JSONResponse:

    return JSONResponse(
        status_code=503,
        content={
            "code": "RATE_LIMITER_UNAVAILABLE",
            "message": "服务暂时不可用，请稍后重试",
        },
    )


# 3. 服务JWT认证失败
async def service_authentication_handler(
    request: Request,
    exc: ServiceAuthenticationError,
) -> JSONResponse:

    return JSONResponse(
        status_code=401,

        headers={
            "WWW-Authenticate": "Bearer",
        },

        content={
            "code": "SERVICE_AUTH_FAILED",
            "message": "服务身份认证失败",
        },
    )



# 4. 服务认证基础设施不可用
async def service_auth_unavailable_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:

    return JSONResponse(
        status_code=503,
        content={
            "code": "SERVICE_AUTH_UNAVAILABLE",
            "message": "服务认证暂时不可用",
        },
    )


# 5. 会话访问权限不足
async def thread_access_denied_handler(
    request: Request,
    exc: ThreadAccessDeniedError,
) -> JSONResponse:

    return JSONResponse(
        status_code=403,
        content={
            "code": "THREAD_ACCESS_DENIED",
            "message": "会话不存在或无权访问",
        },
    )


# 6. 会话归属服务不可用
async def thread_ownership_unavailable_handler(
    request: Request,
    exc: ThreadOwnershipUnavailableError,
) -> JSONResponse:

    return JSONResponse(
        status_code=503,
        content={
            "code": "THREAD_OWNERSHIP_UNAVAILABLE",
            "message": "会话服务暂时不可用",
        },
    )

async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """只返回已知字段位置。默认的 input、额外字段名和校验上下文都可能包含敏感值。"""
    detail = []
    for error in exc.errors():
        loc = error.get("loc", ())
        field = loc[1] if len(loc) > 1 and loc[1] in ("message", "thread_id") else None
        detail.append({
            "loc": ["body", field] if field else ["body"],
            "type": error["type"],
            "msg": "请求参数不合法",
        })
    return JSONResponse(status_code=422, content={"detail": detail})


# 7. 统一注册全局异常处理器
def register_exception_handlers(
    app: FastAPI,
) -> None:
    """
    注册HealthPilot AI全局HTTP异常处理器。

    应在FastAPI应用创建阶段调用。
    """

    app.add_exception_handler(RequestValidationError, request_validation_handler)

    # 请求限流
    app.add_exception_handler(
        RateLimitExceededError,
        rate_limit_exception_handler,
    )

    app.add_exception_handler(
        RateLimiterUnavailableError,
        rate_limiter_unavailable_handler,
    )

    # 服务身份认证
    app.add_exception_handler(
        ServiceAuthenticationError,
        service_authentication_handler,
    )

    app.add_exception_handler(
        ServiceAuthConfigurationError,
        service_auth_unavailable_handler,
    )

    app.add_exception_handler(
        ReplayProtectionUnavailableError,
        service_auth_unavailable_handler,
    )

    # 会话归属校验
    app.add_exception_handler(
        ThreadAccessDeniedError,
        thread_access_denied_handler,
    )

    app.add_exception_handler(
        ThreadOwnershipUnavailableError,
        thread_ownership_unavailable_handler,
    )
