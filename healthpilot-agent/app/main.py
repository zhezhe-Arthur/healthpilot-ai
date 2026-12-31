
import logging
from functools import partial

from contextlib import (
    asynccontextmanager,
    ExitStack,
)

from app.infrastructure.checkpoint_pool import (
    open_persistent_checkpointer,
)

from app.memory.safe_checkpoint_repository import (
    SafeCheckpointRepository,
)

from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
)

from app.agent.health_agent import create_health_agent

from fastapi import FastAPI

from anyio import to_thread, CancelScope

from redis.exceptions import RedisError

from app.config import settings

from app.api.health import router as health_router

from app.api.chat import router as chat_router

from app.api.exception_handlers import  register_exception_handlers
from app.infrastructure.service_auth import  load_public_key

from app.infrastructure.redis_client import (
    ping_redis,
    close_redis,
)

from app.infrastructure.java_business_client import (
    JavaBusinessClient,
)

from app.infrastructure.thread_ownership_repository import (
    ThreadOwnershipRepository,
)

from app.services.environment_service import (
    open_environment_service,
)
from app.memory.pending_interrupt_repository import PendingInterruptRepository
from app.api.reminder_environment import router as reminder_environment_router


logger = logging.getLogger(__name__)

# 1. FastAPI应用生命周期
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI应用生命周期管理。

    启动阶段：
        1. 设置AnyIO线程池容量。
        2. 加载RSA公钥。
        3. 检查Redis服务。

    关闭阶段：
        1. 释放Redis连接资源。
        2. 恢复线程池容量。
    """

    # 获取AnyIO线程池限制器
    limiter = (
        to_thread.current_default_thread_limiter()
    )

    # 保存原始线程池容量
    original_tokens = limiter.total_tokens

    # Java业务HTTP客户端
    java_client: JavaBusinessClient | None = None

    # 应用共享资源管理器
    resource_stack = ExitStack()

    try:

        # 设置线程池容量
        limiter.total_tokens = (
            settings.app_thread_pool_tokens
        )

        logger.info(
            "AnyIO 线程池容量：%s -> %s",
            original_tokens,
            limiter.total_tokens,
        )

        # 加载并缓存RSA公钥
        await to_thread.run_sync(
            load_public_key
        )

        logger.info(
            "服务JWT RSA公钥加载成功"
        )
        # 创建Java业务HTTP客户端
        java_client = JavaBusinessClient()

        # 保存到FastAPI应用状态
        app.state.java_business_client = java_client

        logger.info(
            "Java业务HTTP客户端初始化成功"
        )

        # 检查Redis服务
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

            logger.warning(
                "Redis 不可用，应用继续启动：%s",
                type(exc).__name__,
            )
        # 初始化 MySQL 持久化 Checkpointer
        logger.info(
            "开始初始化 MySQL 持久化 Checkpointer"
        )

        # 1. 初始化 Checkpointer 共享资源
        resources = await to_thread.run_sync(
            resource_stack.enter_context,
            open_persistent_checkpointer(),
        )

        # 2. 获取持久化 Checkpointer
        checkpointer = resources.checkpointer

        app.state.checkpointer = checkpointer

        logger.info(
            "MySQL 持久化 Checkpointer 初始化成功"
        )

        # 3. 创建安全指针 Repository
        safe_checkpoint_repository = (
            SafeCheckpointRepository(
                engine=resources.engine
            )
        )

        # 4. 创建持久化安全状态注册表
        registry = SafeCheckpointRegistry(
            repository=safe_checkpoint_repository
        )

        app.state.safe_checkpoint_registry = registry

        # 5. 创建待审批 Checkpoint Repository
        pending_interrupt_repository = (
            PendingInterruptRepository(
                engine=resources.engine,
            )
        )

        app.state.pending_interrupt_repository = (
            pending_interrupt_repository
        )

        logger.info(
            "人工审批 Checkpoint Repository 初始化成功"
        )

        logger.info(
            "持久化安全 Checkpoint 注册表初始化成功"
        )
        # 创建会话归属 Repository
        thread_ownership_repository = (
            ThreadOwnershipRepository(
                engine=resources.engine
            )
        )

        # 保存到 FastAPI 应用状态
        app.state.thread_ownership_repository = (
            thread_ownership_repository
        )

        logger.info(
            "MySQL 会话归属服务初始化成功"
        )

        # 初始化环境聚合服务
        environment_service = await to_thread.run_sync(
            resource_stack.enter_context,
            open_environment_service(),
        )

        app.state.environment_service = (
            environment_service
        )

        logger.info(
            "EnvironmentService 初始化完成"
        )

        # 5. 创建 Health Agent
        health_agent = await to_thread.run_sync(
            partial(create_health_agent, enable_memory_hitl=True),
            checkpointer,
        )

        app.state.health_agent = health_agent

        logger.info(
            "Health Agent 初始化成功"
        )

        yield
    finally:
        try:
            # 防止应用关闭期间资源清理被取消
            with CancelScope(shield=True):
                try:
                    # 1. 清除 Health Agent 引用
                    app.state.health_agent = None
                    app.state.safe_checkpoint_registry = None
                    app.state.pending_interrupt_repository = None
                    app.state.thread_ownership_repository = None
                    app.state.environment_service = None

                    # 2. 释放 Checkpointer 及 MySQL 连接池
                    try:
                        await to_thread.run_sync(
                            resource_stack.close
                        )
                        logger.info(
                            "Checkpointer MySQL 资源已释放"
                        )
                    finally:
                        app.state.checkpointer = None

                finally:
                    try:
                        # 2. 释放 Java HTTP 连接池
                        if java_client is not None:
                            try:
                                await to_thread.run_sync(
                                    java_client.close
                                )

                                logger.info(
                                    "Java HTTP连接资源已释放"
                                )
                            finally:
                                app.state.java_business_client = None
                    finally:
                        # 3. 释放 Redis 连接资源
                        await to_thread.run_sync(
                            close_redis
                        )
                        logger.info(
                            "EnvironmentService 和 Checkpointer 资源已释放"
                        )

        finally:

            # 4. 恢复原始线程池容量
            limiter.total_tokens = original_tokens

            logger.info(
                "AnyIO 线程池容量已恢复：%s",
                original_tokens,
            )




# 2. FastAPI应用工厂
def create_app() -> FastAPI:
    """
    创建并配置FastAPI应用。
    """

    # 创建应用实例
    application = FastAPI(
        title="HealthPilot project AI Agent",
        description="健康计划智能体服务",
        version="1.0.0",
        lifespan=lifespan,
    )

    # 注册全局异常处理器
    register_exception_handlers(
        application
    )
    # 注册健康检查接口
    application.include_router(
        health_router
    )
    # 注册Agent对话接口
    application.include_router(
        chat_router
    )

    application.include_router(
        reminder_environment_router
    )
    return application


# 3. 创建全局应用实例
app = create_app()
