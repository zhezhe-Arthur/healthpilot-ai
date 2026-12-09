from fastapi import FastAPI, Depends, Request
from fastapi.responses import JSONResponse

import logging

from anyio import to_thread

from contextlib import asynccontextmanager

# 导入健康检查模块的路由
from app.api.health import (
    router as health_router,
)

from app.api.chat import (
    router as chat_router,
)
from app.config import settings

from redis.exceptions import RedisError

from app.infrastructure.redis_client import ping_redis, close_redis

from app.infrastructure.rate_limiter import (
    RateLimitExceededError,
    RateLimiterUnavailableError,
    check_global_rate_limit,
    enforce_chat_rate_limit,
)

# 初始化日志对象
logger = logging.getLogger(__name__)


# FastAPI 应用生命周期
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI 应用生命周期管理。
    启动阶段：
        1. 设置 AnyIO 线程池容量。
        2. 检查 Redis 服务连通性。

    关闭阶段：
        1. 关闭 Redis 客户端。
        2. 断开 Redis 连接池。
        3. 恢复原有线程池容量。
    """

    # 1. 获取 AnyIO 线程池限制器
    limiter = to_thread.current_default_thread_limiter()

    # 保存原始容量
    original_tokens = limiter.total_tokens

    try:
        # 2. 设置线程池容量
        limiter.total_tokens = (
            settings.app_thread_pool_tokens
        )

        logger.info(
            "AnyIO 线程池容量：%s -> %s",
            original_tokens,
            limiter.total_tokens,
        )

        # 3. 检查 Redis 服务
        try:
            available = await to_thread.run_sync(
                ping_redis
            )
            if available:
                logger.info("Redis 连接成功")
            else:
                logger.warning(
                    "Redis 健康检查失败，应用继续启动"
                )
        except RedisError as exc:
            # Redis 当前属于辅助缓存服务
            # 连接失败不阻止应用启动
            logger.warning(
                "Redis 不可用，应用继续启动：%s",
                type(exc).__name__,
            )
        yield

    finally:
        try:
            # 释放 Redis 连接资源
            await to_thread.run_sync(
                close_redis
            )

            logger.info(
                "Redis 连接资源已释放"
            )

        finally:
            # 恢复原始线程池容量
            limiter.total_tokens = original_tokens
            logger.info(
                "AnyIO 线程池容量已恢复：%s",
                original_tokens,
            )

def require_global_rate_limit() -> None:

    result = check_global_rate_limit()

    if not result.allowed:

        raise RateLimitExceededError(
            scope="global",
            result=result,
        )

def create_app() -> FastAPI:
    """
    应用工厂函数。

    负责创建 FastAPI 应用、
    注册路由及管理全局配置。
    """

    # 创建 FastAPI 应用实例
    application = FastAPI(
        title="HealthPilot project AI Agent",
        description="健康计划智能体服务",
        version="1.0.0",
        # 注册应用生命周期管理函数
        lifespan=lifespan,
    )

    # 请求限流异常处理
    @application.exception_handler(RateLimitExceededError)
    async def rate_limit_exception_handler(
            request: Request,
            exc: RateLimitExceededError,
    ):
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

    # Redis 限流服务不可用


    @application.exception_handler(
        RateLimiterUnavailableError
    )
    async def rate_limiter_unavailable_handler(
            request: Request,
            exc: RateLimiterUnavailableError,
    ):
        return JSONResponse(
            status_code=503,
            content={
                "code": "RATE_LIMITER_UNAVAILABLE",
                "message": "服务暂时不可用，请稍后重试",
            },
        )

    # 注册健康检查接口
    application.include_router(
        health_router
    )

    # 注册 Agent 对话接口
    application.include_router(
        chat_router
    )

    # 返回创建完成的应用
    return application


# 创建全局应用实例
# 供 Uvicorn 启动服务时使用
app = create_app()