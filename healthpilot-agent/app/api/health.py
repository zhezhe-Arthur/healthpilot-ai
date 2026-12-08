from fastapi import APIRouter

from pydantic import BaseModel

from app.config import settings


# 创建健康检查路由对象
router = APIRouter(
    tags=["Health"],
)


# 定义健康检查响应结构
class HealthResponse(BaseModel):

    # 服务运行状态
    status: str

    # 服务名称
    service: str

    # 当前运行环境
    environment: str


# 注册健康检查接口
@router.get(
    "/health",
    response_model=HealthResponse,
)
async def health() -> HealthResponse:
    """健康检查接口。"""

    return HealthResponse(

        status="ok",

        service="health-pilot-agent",

        environment=settings.app_env,
    )
