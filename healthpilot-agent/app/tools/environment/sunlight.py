from datetime import (
    date,
    datetime,
    timezone,
)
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
    SourceInfo,
    SunlightInfo,
    WeatherForecastInfo,
)

from app.tools.environment.normalization import (
    read_object,
    read_text,
)

# 1. 日照信息查询工具
class SunlightTool:
    """
    日照信息查询工具。

    主要职责：
        1. 查询指定日期的日出日落。
        2. 计算理论白昼时长。
        3. 处理时区转换。
        4. 复用天气预报中的天文数据。

    不负责：
        1. 推测实际阳光照射时长。
        2. 生成疾病治疗方案。
        3. 修改用户健康计划。
    """

    SUN_PATH = "/v7/astronomy/sun"

    # 最大查询范围，包含当天
    MAX_FORECAST_DAYS = 60

    def __init__(
        self,
        client: QWeatherClient,
    ):

        self._client = client

    # 2. 获取地区时区
    @staticmethod
    def _get_location_timezone(
        location: LocationInfo,
    ) -> ZoneInfo:

        if not isinstance(
            location,
            LocationInfo,
        ):

            raise ValueError(
                "必须传入有效的 LocationInfo"
            )

        try:

            return ZoneInfo(
                location.timezone
            )

        except (
            ZoneInfoNotFoundError,
            ValueError,
        ):

            raise QWeatherResponseError(
                "日照查询地区时区不合法"
            ) from None

    # 3. 校验查询日期
    def _validate_date(
        self,
        target_date: date | None,
        location_timezone: ZoneInfo,
    ) -> date:

        # 获取查询地区当地日期
        today = datetime.now(
            location_timezone
        ).date()

        # 默认查询当天
        if target_date is None:

            target_date = today

        # 禁止传入其他类型
        if type(target_date) is not date:

            raise ValueError(
                "日照查询日期必须为 date 类型"
            )

        # 计算日期差
        offset = (
            target_date - today
        ).days

        if not (
            0 <= offset
            < self.MAX_FORECAST_DAYS
        ):

            raise ValueError(
                "日照查询日期必须在未来60天内"
                "（包含当天）"
            )

        return target_date

    # 4. 解析天文时间
    @staticmethod
    def _parse_datetime(
        raw: object,
    ) -> datetime | None:

        value = read_text(raw)

        # 日出和日落可能不存在
        if value is None:
            return None

        try:

            result = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

        except ValueError:

            raise QWeatherResponseError(
                "日照时间格式不合法"
            ) from None

        # 禁止没有时区的时间
        if (
            result.tzinfo is None
            or result.utcoffset() is None
        ):

            raise QWeatherResponseError(
                "日照时间必须包含时区"
            )

        return result

    # 5. 计算理论白昼时长
    @staticmethod
    def _calculate_daylight_minutes(
        sunrise: datetime | None,
        sunset: datetime | None,
    ) -> int | None:

        # 极昼、极夜等特殊情况
        if (
            sunrise is None
            or sunset is None
        ):

            return None

        # 使用绝对时间计算
        duration_seconds = (
            sunset.timestamp()
            - sunrise.timestamp()
        )

        # 无法通过简单减法确定白昼时长
        if not 0 <= duration_seconds <= 86400:

            return None

        # 转换为分钟
        return round(
            duration_seconds / 60
        )

    # 6. 解析数据来源
    def _parse_source(
        self,
        payload: dict[str, Any],
        fetched_at: datetime,
    ) -> SourceInfo:

        # 日出日落接口使用旧版 refer 结构
        refer = read_object(
            payload.get("refer")
        )

        try:

            return SourceInfo(

                provider="qweather",

                fetched_at=fetched_at,

                updated_at=(
                    self._parse_datetime(
                        payload.get("updateTime")
                    )
                ),

                source_url=read_text(
                    payload.get("fxLink")
                ),

                attributions=(
                    refer.get("sources") or []
                ),

                licenses=(
                    refer.get("license") or []
                ),
            )

        except ValidationError:

            raise QWeatherResponseError(
                "日照数据来源格式不合法"
            ) from None

    # 7. 构建标准日照信息
    def _build_sunlight_info(
        self,
        *,
        location: LocationInfo,
        target_date: date,
        location_timezone: ZoneInfo,
        sunrise: datetime | None,
        sunset: datetime | None,
        source: SourceInfo,
    ) -> SunlightInfo:

        # 转换为地区当地时间
        if sunrise is not None:

            sunrise = sunrise.astimezone(
                location_timezone
            )

        if sunset is not None:

            sunset = sunset.astimezone(
                location_timezone
            )

        # 校验天文事件对应日期
        for event in (sunrise, sunset):

            if (
                event is not None
                and event.date() != target_date
            ):

                raise QWeatherResponseError(
                    "日照数据日期与目标日期不一致"
                )

        # 计算理论白昼时长
        daylight_minutes = (
            self._calculate_daylight_minutes(
                sunrise,
                sunset,
            )
        )

        try:

            return SunlightInfo(

                # 地区 ID
                location_id=(
                    location.location_id
                ),

                # 当地日期
                local_date=target_date,

                # 当地日出时间
                sunrise=sunrise,

                # 当地日落时间
                sunset=sunset,

                # 理论白昼时长
                daylight_minutes=(
                    daylight_minutes
                ),

                # 暂无真实日照时长数据
                sunshine_minutes=None,

                # 数据来源
                source=source,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "日照数据校验失败"
            ) from None

    # 8. 查询指定日期日照信息
    def get_sunlight(
        self,
        location: LocationInfo,
        *,
        target_date: date | None = None,
    ) -> SunlightInfo:

        # 8.1 获取地区时区
        location_timezone = (
            self._get_location_timezone(
                location
            )
        )

        # 8.2 校验查询日期
        target_date = self._validate_date(
            target_date,
            location_timezone,
        )

        # 使用与天气接口一致的区域坐标
        coordinates = (
            f"{location.longitude:.2f},"
            f"{location.latitude:.2f}"
        )

        # 8.3 请求日出日落接口
        payload = self._client.get(

            self.SUN_PATH,

            params={
                "location": coordinates,
                "date": target_date.strftime(
                    "%Y%m%d"
                ),
            },
        )

        # 8.4 记录获取时间
        fetched_at = datetime.now(
            timezone.utc
        )

        # 日出日落允许为空，但字段不能全部缺失
        if (
            "sunrise" not in payload
            and "sunset" not in payload
        ):

            raise QWeatherResponseError(
                "日照响应缺少天文时间字段"
            )

        # 8.5 解析日出时间
        sunrise = self._parse_datetime(
            payload.get("sunrise")
        )

        # 8.6 解析日落时间
        sunset = self._parse_datetime(
            payload.get("sunset")
        )

        # 8.7 获取数据来源
        source = self._parse_source(
            payload,
            fetched_at,
        )

        # 8.8 返回标准日照数据
        return self._build_sunlight_info(

            location=location,

            target_date=target_date,

            location_timezone=location_timezone,

            sunrise=sunrise,

            sunset=sunset,

            source=source,
        )

    # 9. 从天气预报中提取日照数据
    def from_forecast(
        self,
        location: LocationInfo,
        forecast: WeatherForecastInfo,
    ) -> list[SunlightInfo]:
        """
        复用每日天气预报的天文信息。

        不额外发送 HTTP 请求。
        """

        location_timezone = (
            self._get_location_timezone(
                location
            )
        )

        if not isinstance(
            forecast,
            WeatherForecastInfo,
        ):

            raise ValueError(
                "必须传入有效的天气预报数据"
            )

        # 避免不同区域的数据混用
        if (
            forecast.location_id
            != location.location_id
        ):

            raise ValueError(
                "天气预报与日照查询区域不一致"
            )

        results: list[SunlightInfo] = []

        for day in forecast.daily:

            sunlight = (
                self._build_sunlight_info(

                    location=location,

                    target_date=day.forecast_date,

                    location_timezone=(
                        location_timezone
                    ),

                    sunrise=day.sunrise,

                    sunset=day.sunset,

                    # 保留原始数据来源和获取时间
                    source=forecast.source,
                )
            )

            results.append(sunlight)

        # 按照日期排列
        results.sort(
            key=lambda item: item.local_date
        )

        return results