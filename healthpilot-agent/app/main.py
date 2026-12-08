from fastapi import FastAPI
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

# 初始化日志对象

logger = logging.getLogger(__name__)


# FastAPI 应用生命周期

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    管理 FastAPI 应用生命周期。

    yield 之前：
        应用启动时执行。

    yield 之后：
        应用关闭时执行。
    """

    # 应用启动阶段

    # 获取 AnyIO 默认线程池容量限制器
    limiter = (
        to_thread.current_default_thread_limiter()
    )

    # 保存原始容量
    previous_tokens = limiter.total_tokens

    # 从环境变量配置中获取目标容量
    target_tokens = (
        settings.app_thread_pool_tokens
    )

    # 修改线程池执行容量
    limiter.total_tokens = target_tokens

    logger.info(
        "同步线程池容量初始化完成：%s -> %s",
        previous_tokens,
        limiter.total_tokens,
    )

    try:
        # 应用在此期间接收并处理 HTTP 请求
        yield

    finally:
        # 应用关闭阶段

        # 恢复原来的线程池容量
        # 避免同一运行环境中的其他应用或测试受到影响
        limiter.total_tokens = previous_tokens

        logger.info(
            "应用关闭，线程池容量已恢复：%s",
            previous_tokens,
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