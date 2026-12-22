from datetime import (
    date,
    datetime,
    timezone,
    timedelta,
)

from zoneinfo import ZoneInfo

from app.runtime_context import (
    EnvironmentToolContext,
)

from app.tools.environment.agent_tools import (
    project_environment,
)


def build_plan_environment(
    week_start_date: date,
    context: EnvironmentToolContext | None,
) -> dict:

    # 1. 环境服务不可用
    if (
        context is None
        or context.service is None
    ):

        return {
            "status": "unavailable",
            "reason": "环境查询服务不可用",
        }

    # 2. 尚未确认所在区域
    if context.location is None:

        return {
            "status": "location_required",
            "reason": "用户尚未确认所在区域",
        }

    location = context.location

    # 3. 获取当地日期
    today = datetime.now(timezone.utc).astimezone(
        ZoneInfo(location.timezone)
    ).date()

    week_end_date = (
        week_start_date + timedelta(days=6)
    )

    forecast_end_date = (
        today + timedelta(days=6)
    )

    # 4. 检查目标周与预测周期是否重叠
    if (
        week_end_date < today
        or week_start_date > forecast_end_date
    ):

        return {
            "status": "outside_forecast_window",
            "reason": (
                "目标计划周期不在当前七天预报范围内"
            ),
        }

    # 5. 获取计划所需的环境数据
    context_data = context.service.collect(

        location,

        fields={
            "weather_forecast",
            "air_quality_forecast",
            "sunlight",
        },

        forecast_days=7,
    )

    data = project_environment(
        context_data
    )

    start = week_start_date.isoformat()

    end = week_end_date.isoformat()

    # 6. 过滤不属于目标周的天气预报
    for name in (
        "weather_forecast",
        "air_quality_forecast",
    ):

        forecast = data.get(name)

        if not isinstance(forecast, dict):
            continue

        forecast["daily"] = [

            item

            for item in forecast.get(
                "daily",
                [],
            )

            if start <= item["forecast_date"] <= end
        ]

        if not forecast["daily"]:

            data.pop(name, None)

            data.setdefault(
                "unavailable",
                {},
            )[name] = "outside_forecast_window"

    # 7. 过滤日照日期
    sunlight = data.get("sunlight")

    if isinstance(sunlight, list):

        data["sunlight"] = [

            item

            for item in sunlight

            if start <= item["local_date"] <= end
        ]

        if not data["sunlight"]:

            data.pop("sunlight", None)

            data.setdefault(
                "unavailable",
                {},
            )["sunlight"] = "outside_forecast_window"

    available = any(
        bool(data.get(name))
        for name in (
            "weather_forecast",
            "air_quality_forecast",
            "sunlight",
        )
    )

    # 8. 返回计划环境上下文
    return {

        "status": (
            "available"
            if available
            else "unavailable"
        ),

        "weekStartDate": start,

        "weekEndDate": end,

        "data": data,

        "notice": (
            "仅使用与目标计划日期对应的数据。"
            "环境信息仅供计划编制参考，"
            "执行当天仍需重新评估环境风险。"
        ),
    }