import logging

from datetime import (
    date,
    datetime,
    timezone,
    timedelta,
)

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError,
)

from app.runtime_context import (
    EnvironmentToolContext,
)

from app.tools.environment.agent_tools import (
    project_environment,
)


logger = logging.getLogger(__name__)


# 1. 七天计划需要的环境字段
PLAN_ENVIRONMENT_FIELDS = {
    "weather_forecast",
    "air_quality_forecast",
    "sunlight",
}


# 2. 所在区域异常状态
LOCATION_REASONS = {
    "location_required": "用户尚未确认所在区域",
    "location_invalid": "用户所在区域数据无效",
    "location_unavailable": "用户所在区域暂时无法查询",
}


# 3. 环境数据使用说明
ENVIRONMENT_NOTICE = (
    "仅使用与目标计划日期对应的环境数据。"
    "环境信息仅供计划编制参考，"
    "数据缺失不代表环境安全，"
    "实际执行当天仍需重新评估环境风险。"
)


# 4. 生成日期范围
def date_range(
    start: date,
    end: date,
) -> list[str]:

    return [
        (start + timedelta(days=offset)).isoformat()

        for offset in range(
            (end - start).days + 1
        )
    ]


# 5. 构建七天计划环境上下文
def build_plan_environment(
    week_start_date: date,
    context: EnvironmentToolContext | None,
) -> dict:

    week_end_date = (
        week_start_date + timedelta(days=6)
    )

    base = {
        "weekStartDate": week_start_date.isoformat(),
        "weekEndDate": week_end_date.isoformat(),
    }

    # 6. 检查环境服务
    if (
        context is None
        or context.service is None
    ):

        return {
            **base,
            "status": "unavailable",
            "reason": "环境查询服务不可用",
        }

    # 7. 解析可信用户所在区域
    resolution = context.resolve_location()

    if (
        resolution.status != "available"
        or resolution.location is None
    ):

        return {
            **base,
            "status": resolution.status,
            "reason": LOCATION_REASONS.get(
                resolution.status,
                "无法获取有效所在区域",
            ),
        }

    location = resolution.location

    # 8. 根据所在区域时区计算当地日期
    try:

        local_zone = ZoneInfo(
            location.timezone
        )

        today = datetime.now(
            timezone.utc
        ).astimezone(
            local_zone
        ).date()

    except (ZoneInfoNotFoundError, ValueError):

        return {
            **base,
            "status": "location_invalid",
            "reason": "所在区域时区无效",
        }

    # 9. 七天天气预报范围
    forecast_end_date = (
        today + timedelta(days=6)
    )

    # 10. 计算目标周与预报范围的交集
    usable_start = max(
        week_start_date,
        today,
    )

    usable_end = min(
        week_end_date,
        forecast_end_date,
    )

    if usable_start > usable_end:

        return {
            **base,
            "status": "outside_forecast_window",
            "reason": (
                "目标计划周期不在当前七天预报范围内"
            ),
        }

    # 11. 检查环境查询预算
    if not context.budget.claim(
        "environment"
    ):

        return {
            **base,
            "status": "limit_reached",
            "reason": "本轮环境查询次数已达到限制",
        }

    # 12. 调用环境聚合服务
    try:

        environment = context.service.collect(
            location,
            fields=PLAN_ENVIRONMENT_FIELDS.copy(),
            forecast_days=7,
        )

        data = project_environment(
            environment
        )

    except Exception as exc:

        logger.warning(
            "计划环境数据收集失败：%s",
            type(exc).__name__,
        )

        return {
            **base,
            "status": "unavailable",
            "reason": "计划环境数据暂时不可用",
        }

    # 13. 构建目标日期集合
    target_dates = set(
        date_range(
            week_start_date,
            week_end_date,
        )
    )

    usable_dates = set(
        date_range(
            usable_start,
            usable_end,
        )
    )

    coverage = {}

    unavailable = data.setdefault(
        "unavailable",
        {},
    )

    # 14. 过滤天气及空气质量预报
    for name in (
        "weather_forecast",
        "air_quality_forecast",
    ):

        forecast = data.get(name)

        daily = []

        if isinstance(forecast, dict):

            daily = [
                item

                for item in forecast.get(
                    "daily",
                    [],
                )

                if item["forecast_date"]
                in usable_dates
            ]

        if daily:

            forecast["daily"] = daily

        else:

            data.pop(name, None)

            unavailable.setdefault(
                name,
                "no_matching_forecast_dates",
            )

        covered = {
            item["forecast_date"]
            for item in daily
        }

        coverage[name] = {
            "coveredDates": sorted(covered),
            "missingDates": sorted(
                target_dates - covered
            ),
        }

    # 15. 过滤日照数据
    sunlight = [
        item

        for item in data.get("sunlight", [])

        if item["local_date"] in usable_dates
    ]

    if sunlight:

        data["sunlight"] = sunlight

    else:

        data.pop("sunlight", None)

        unavailable.setdefault(
            "sunlight",
            "no_matching_sunlight_dates",
        )

    sunlight_dates = {
        item["local_date"]
        for item in sunlight
    }

    coverage["sunlight"] = {
        "coveredDates": sorted(sunlight_dates),
        "missingDates": sorted(
            target_dates - sunlight_dates
        ),
    }

    # 16. 判断整体数据覆盖情况
    available = any(
        item["coveredDates"]
        for item in coverage.values()
    )

    complete = all(
        not item["missingDates"]
        for item in coverage.values()
    )

    if complete:
        coverage_status = "complete"

    elif available:
        coverage_status = "partial"

    else:
        coverage_status = "none"

    # 17. 返回模型环境上下文
    return {
        **base,

        "status": (
            "available"
            if available
            else "unavailable"
        ),

        "coverageStatus": coverage_status,

        "locationTimezone": location.timezone,

        "forecastWindow": {
            "startDate": today.isoformat(),
            "endDate": forecast_end_date.isoformat(),
        },

        "usableWindow": {
            "startDate": usable_start.isoformat(),
            "endDate": usable_end.isoformat(),
        },

        "coverage": coverage,

        "data": data,

        "notice": ENVIRONMENT_NOTICE,
    }