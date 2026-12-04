from fastapi import FastAPI

# 导入健康检查模块的路由
from app.api.health import (
    router as health_router,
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
    )

    # 将健康检查路由注册到应用中
    application.include_router(
        health_router
    )

    # 返回创建完成的应用
    return application


# 创建全局应用实例
# 供 Uvicorn 启动服务时使用
app = create_app()