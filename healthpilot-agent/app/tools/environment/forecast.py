from datetime import datetime, timezone
from typing import Any

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError,
)

from pydantic import ValidationError

from app.infrastructure.qweather_client import (
    QWeatherClient,
    QWeatherResponseError,
)

from app.schemas.environment import (
    LocationInfo,
    WeatherPeriodInfo,
    DailyWeatherInfo,
    WeatherForecastInfo,
)

from app.tools.environment.normalization import (
    read_object,
    read_number,
    read_text,
    read_measurement,
    read_percent,
    parse_metadata_source,
)


# 1. 天气预报工具
class WeatherForecastTool:
    """
    多日天气预报工具。

    默认查询未来7天。

    主要职责：
        1. 构建天气预报请求。
        2. 解析每日天气数据。
        3. 分别解析白天和夜间预报。
        4. 转换地区当地日期。
        5. 返回标准化天气预报。
    """

    FORECAST_PATH = "/weather/v1/daily"

    def __init__(
        self,
        client: QWeatherClient,
    ):

        self._client = client

    # 2. 构建请求路径
    def _build_path(
        self,
        location: LocationInfo,
    ) -> str:

        latitude = (
            f"{location.latitude:.2f}"
        )

        longitude = (
            f"{location.longitude:.2f}"
        )

        return (
            f"{self.FORECAST_PATH}"
            f"/{latitude}/{longitude}"
        )

    # 3. 解析时间字段
    @staticmethod
    def _parse_datetime(
        raw: object,
        *,
        required: bool = False,
    ) -> datetime | None:

        value = read_text(raw)

        if value is None:

            if required:

                raise QWeatherResponseError(
                    "天气预报缺少必要时间字段"
                )

            return None

        try:

            result = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

        except ValueError:

            raise QWeatherResponseError(
                "天气预报时间格式不合法"
            ) from None

        # 禁止没有时区的时间
        if (
            result.tzinfo is None
            or result.utcoffset() is None
        ):

            raise QWeatherResponseError(
                "天气预报时间必须包含时区"
            )

        return result

    # 4. 解析地区时区
    @staticmethod
    def _get_location_timezone(
        location: LocationInfo,
    ) -> ZoneInfo:

        try:

            return ZoneInfo(
                location.timezone
            )

        except (
            ZoneInfoNotFoundError,
            ValueError,
        ):

            raise QWeatherResponseError(
                "天气预报地区时区不合法"
            ) from None

    # 5. 解析白天或夜间预报
    def _parse_period(
        self,
        raw: object,
    ) -> WeatherPeriodInfo | None:

        if raw is None:
            return None

        period = read_object(raw)

        # 天气现象
        condition = read_object(
            period.get("condition")
        )

        # 风力信息
        wind = read_object(
            period.get("wind")
        )

        # 降水信息
        precipitation = read_object(
            period.get("precipitation")
        )

        try:
            return WeatherPeriodInfo(
                # 时段开始时间
                forecast_start_at=(
                    self._parse_datetime(
                        period.get(
                            "forecastStartTime"
                        ),
                        required=True,
                    )
                ),

                # 时段结束时间
                forecast_end_at=(
                    self._parse_datetime(
                        period.get(
                            "forecastEndTime"
                        ),
                        required=True,
                    )
                ),

                # 天气描述
                condition=read_text(
                    condition.get("text")
                ),

                # 平均相对湿度
                humidity_percent=read_percent(
                    period.get("humidity")
                ),

                # 降水概率
                precipitation_probability=(
                    read_percent(
                        precipitation.get(
                            "probability"
                        )
                    )
                ),

                # 累计降水量
                precipitation_mm=(
                    read_measurement(
                        precipitation.get(
                            "amount"
                        ),
                        expected_unit="mm",
                    )
                ),

                # 风速：m/s 转 km/h
                wind_speed_kmh=(
                    read_measurement(
                        wind.get("speed"),
                        expected_unit="m/s",
                        factor=3.6,
                    )
                ),

                # 云量
                cloud_cover_percent=(
                    read_percent(
                        period.get("cloudCover")
                    )
                ),
            )

        except ValidationError:

            raise QWeatherResponseError(
                "天气预报时段数据不合法"
            ) from None

    # 6. 解析单日天气预报
    def _parse_daily(
        self,
        raw: object,
        location_timezone: ZoneInfo,
    ) -> DailyWeatherInfo:

        day = read_object(raw)

        # 6.1 获取每日开始时间
        forecast_start = self._parse_datetime(
            day.get("forecastStartTime"),
            required=True,
        )

        # 6.2 获取每日结束时间
        forecast_end = self._parse_datetime(
            day.get("forecastEndTime"),
            required=True,
        )

        # 必要时间字段保护
        if (
            forecast_start is None
            or forecast_end is None
        ):

            raise QWeatherResponseError(
                "每日天气预报缺少时间范围"
            )

        # 6.3 转换为地区当地时间
        local_start = (
            forecast_start.astimezone(
                location_timezone
            )
        )

        local_end = (
            forecast_end.astimezone(
                location_timezone
            )
        )

        # 6.4 获取天文数据
        astro = read_object(
            day.get("astro")
        )

        # 6.5 解析白天和夜间预报
        daytime = self._parse_period(
            day.get("daytime")
        )

        nighttime = self._parse_period(
            day.get("nighttime")
        )

        # 6.6 构建统一每日预报
        try:

            return DailyWeatherInfo(

                # 使用查询地区当地日期
                forecast_date=local_start.date(),

                forecast_start_at=local_start,

                forecast_end_at=local_end,

                # 最高温度
                temperature_max_c=(
                    read_measurement(
                        day.get("temperatureMax"),
                        expected_unit="°C",
                    )
                ),

                # 最低温度
                temperature_min_c=(
                    read_measurement(
                        day.get("temperatureMin"),
                        expected_unit="°C",
                    )
                ),

                # 日出
                sunrise=self._parse_datetime(
                    astro.get("sunrise")
                ),

                # 日落
                sunset=self._parse_datetime(
                    astro.get("sunset")
                ),

                # 当日最大紫外线指数
                uv_index=read_number(
                    day.get("uvIndexMax")
                ),

                daytime=daytime,

                nighttime=nighttime,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "每日天气预报数据不合法"
            ) from None

    # 7. 解析完整天气预报
    def _parse_forecast(
        self,
        payload: dict[str, Any],
        location: LocationInfo,
        fetched_at: datetime,
        requested_days: int,
    ) -> WeatherForecastInfo:

        source = parse_metadata_source(
            payload,
            fetched_at,
        )

        location_timezone = (
            self._get_location_timezone(
                location
            )
        )

        # 获取每日预报列表
        raw_days = payload.get("days")

        if (
            not isinstance(raw_days, list)
            or not raw_days
            or len(raw_days) > requested_days
        ):

            raise QWeatherResponseError(
                "天气预报列表数量不合法"
            )

        daily: list[DailyWeatherInfo] = []

        seen_dates = set()

        # 逐天转换天气数据
        for raw_day in raw_days:

            day = self._parse_daily(
                raw_day,
                location_timezone,
            )

            # 避免重复日期
            if day.forecast_date in seen_dates:

                raise QWeatherResponseError(
                    "天气预报存在重复日期"
                )

            seen_dates.add(
                day.forecast_date
            )

            daily.append(day)

        # 按日期升序排列
        daily.sort(
            key=lambda item: item.forecast_date
        )

        # 返回标准化天气预报集合
        try:

            return WeatherForecastInfo(

                location_id=(
                    location.location_id
                ),

                source=source,

                daily=daily,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "天气预报结果校验失败"
            ) from None

    # 8. 查询未来天气预报
    def get_forecast(
        self,
        location: LocationInfo,
        *,
        days: int = 7,
    ) -> WeatherForecastInfo:

        # 8.1 校验地区
        if not isinstance(
            location,
            LocationInfo,
        ):

            raise ValueError(
                "必须传入有效的 LocationInfo"
            )

        # 8.2 校验预报天数
        if (
            type(days) is not int
            or not 1 <= days <= 30
        ):

            raise ValueError(
                "预报天数必须在1到30之间"
            )

        # 8.3 构建请求路径
        path = self._build_path(
            location
        )

        # 8.4 发送请求
        payload = self._client.get(

            path,

            params={
                "days": days,
                "lang": "zh",
                "localTime": "true",
            },
        )

        # 8.5 记录数据获取时间
        fetched_at = datetime.now(
            timezone.utc
        )

        # 8.6 解析并返回
        return self._parse_forecast(
            payload,
            location,
            fetched_at,
            requested_days=days,
        )