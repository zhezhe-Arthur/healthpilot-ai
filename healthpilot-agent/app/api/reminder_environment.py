from datetime import datetime, timezone, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)

from app.api.dependencies import (
    require_scheduled_environment_access,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
)

from app.schemas.user_location import (
    UserLocationData,
)

from app.schemas.reminder_environment import (
    ReminderEnvironmentResponse,
)


router = APIRouter(
    prefix="/internal/api/v1/environment",
    tags=["Scheduled Environment"],
)


def clean_text(
    value: str | None,
    max_length: int,
) -> str | None:

    if not value:
        return None

    result = " ".join(
        "".join(
            char if char.isprintable() else " "
            for char in value
        ).split()
    )

    return result[:max_length] or None


def observation_available(
    item,
    now: datetime,
) -> bool:

    if item is None:
        return False

    # 优先使用提供商观测时间或更新时间
    timestamp = (
        getattr(item, "observed_at", None)
        or item.source.updated_at
        or item.source.fetched_at
    )

    age = now - timestamp

    # 工程上的时效窗口
    return (
        timedelta(minutes=-5)
        <= age
        <= timedelta(hours=2)
    )


@router.post(
    "/reminder",
    response_model=ReminderEnvironmentResponse,
)
def get_reminder_environment(
    location: UserLocationData,
    http_request: Request,
    context: Annotated[
        AuthenticatedContext,
        Depends(
            require_scheduled_environment_access
        ),
    ],
) -> ReminderEnvironmentResponse:

    # 1. 获取应用级环境聚合服务
    service = getattr(
        http_request.app.state,
        "environment_service",
        None,
    )

    if service is None:

        raise HTTPException(
            status_code=503,
            detail="环境服务尚未就绪",
        )

    # 2. 复用既有区域编码转换方式
    location_info = location.to_location_info()

    # 3. 查询当天需要的环境数据
    result = service.collect(
        location_info,
        fields={
            "current_weather",
            "air_quality",
            "sunlight",
            "weather_alerts",
        },

        # 动态数据不复用之前生成计划时的缓存
        refresh_dynamic=True,
    )

    now = datetime.now(timezone.utc)

    local_date = now.astimezone(
        ZoneInfo(location_info.timezone)
    ).date()

    # 4. 提取天气信息
    weather = result.current_weather

    if not observation_available(weather, now):
        weather = None

    condition = (
        clean_text(weather.condition, 40)
        if weather is not None
        else None
    )

    temperature = (
        weather.temperature_c
        if weather is not None
        else None
    )

    humidity = (
        weather.humidity_percent
        if weather is not None
        else None
    )

    # 5. 提取空气质量信息
    air_quality = result.air_quality

    if not observation_available(air_quality, now):
        air_quality = None

    aqi = None
    aqi_standard = None

    if air_quality is not None:

        for index in air_quality.indexes:

            standard = clean_text(
                index.standard_code,
                64,
            )

            if standard:

                aqi = index.aqi
                aqi_standard = standard

                break

    # 6. 提取当天理论白昼时长
    daylight_minutes = None

    for sunlight in result.sunlight or []:

        if sunlight.local_date == local_date:

            daylight_minutes = (
                sunlight.daylight_minutes
            )

            break

    # 7. 提取气象预警信息
    alert_present = None

    if observation_available(result.weather_alerts, now):

        alert_present = any(
            alert.message_type != "cancel"
            and (
                alert.expires_at is None
                or alert.expires_at > now
            )
            for alert in result.weather_alerts.alerts
        )

    # 8. 判断数据覆盖情况
    available_count = sum([
        (
            condition is not None
            or temperature is not None
            or humidity is not None
        ),
        aqi is not None,
        daylight_minutes is not None,
        alert_present is not None,
    ])

    if available_count == 4:

        status = "COMPLETE"

    elif available_count > 0:

        status = "PARTIAL"

    else:

        status = "UNAVAILABLE"

    # 9. 返回精简结构化结果
    return ReminderEnvironmentResponse(
        region_key=location.region_key,
        status=status,
        weather_condition=condition,
        temperature_c=temperature,
        humidity_percent=humidity,
        aqi=aqi,
        aqi_standard=aqi_standard,
        daylight_minutes=daylight_minutes,
        alert_present=alert_present,
    )
