from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.infrastructure.qweather_client import (
    QWeatherClient,
    QWeatherResponseError,
)

from app.schemas.environment import (
    LocationInfo,
    CurrentWeatherInfo,
)

from app.tools.environment.normalization import (
    read_object,
    read_number,
    read_text,
    read_measurement,
    read_percent,
    parse_metadata_source,
)


# 1. 实时天气查询工具
class CurrentWeatherTool:
    """
    实时天气查询工具。

    主要职责：
        1. 接收已确认的地理位置信息。
        2. 调用和风天气实时天气 API。
        3. 转换第三方数据格式和单位。
        4. 返回标准化实时天气数据。

    不负责：
        1. 搜索用户所在区域。
        2. 修改用户健康画像。
        3. 生成健康建议。
        4. Redis 缓存。
    """

    CURRENT_WEATHER_PATH = (
        "/weather/v1/current"
    )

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

        # 和风天气新版接口最多支持两位小数
        latitude = (
            f"{location.latitude:.2f}"
        )

        longitude = (
            f"{location.longitude:.2f}"
        )

        return (
            f"{self.CURRENT_WEATHER_PATH}"
            f"/{latitude}/{longitude}"
        )

    # 3. 转换实时天气数据
    def _parse_weather(
        self,
        payload: dict[str, Any],
        location: LocationInfo,
        fetched_at: datetime,
    ) -> CurrentWeatherInfo:

        # 3.1 数据来源
        source = parse_metadata_source(
            payload,
            fetched_at,
        )

        # 3.2 解析天气现象
        condition = read_object(
            payload.get("condition")
        )

        # 3.3 解析风力信息
        wind = read_object(
            payload.get("wind")
        )

        wind_direction = read_object(
            wind.get("direction")
        )

        # 3.4 解析降水信息
        precipitation = read_object(
            payload.get("precipitation")
        )

        # 3.5 获取数据对应时间
        valid_time = read_text(
            payload.get("validTime")
        )

        if valid_time is None:

            raise QWeatherResponseError(
                "实时天气缺少数据有效时间"
            )

        # 3.6 构建标准天气数据
        try:

            weather = CurrentWeatherInfo(

                # 已确认地区 ID
                location_id=(
                    location.location_id
                ),

                # 实时天气数据对应时间
                observed_at=valid_time,

                # 天气现象
                condition=read_text(
                    condition.get("text")
                ),

                # 当前温度：摄氏度
                temperature_c=read_measurement(
                    payload.get("temperature"),
                    expected_unit="°C",
                ),

                # 体感温度：摄氏度
                feels_like_c=read_measurement(
                    payload.get("feelsLike"),
                    expected_unit="°C",
                ),

                # 相对湿度：百分比
                humidity_percent=read_percent(
                    payload.get("humidity")
                ),

                # 风向代码
                wind_direction=read_text(
                    wind_direction.get("compass")
                ),

                # 风速：m/s 转换成 km/h
                wind_speed_kmh=read_measurement(
                    wind.get("speed"),
                    expected_unit="m/s",
                    factor=3.6,
                ),

                # 最近一小时累计降水量
                precipitation_mm=read_measurement(
                    precipitation.get("amount"),
                    expected_unit="mm",
                ),

                # 海平面气压：hPa
                pressure_hpa=read_measurement(
                    payload.get("pressure"),
                    expected_unit="hPa",
                ),

                # 云量：百分比
                cloud_cover_percent=read_percent(
                    payload.get("cloudCover")
                ),

                # 能见度：m 转换成 km
                visibility_km=read_measurement(
                    payload.get("visibility"),
                    expected_unit="m",
                    factor=0.001,
                ),

                # 紫外线指数
                uv_index=read_number(
                    payload.get("uvIndex")
                ),

                # 数据来源
                source=source,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "实时天气数据校验失败"
            ) from None

        # 防止只有元数据而没有实际天气信息
        weather_values = (
            weather.condition,
            weather.temperature_c,
            weather.feels_like_c,
            weather.humidity_percent,
            weather.wind_speed_kmh,
            weather.precipitation_mm,
            weather.pressure_hpa,
            weather.cloud_cover_percent,
            weather.visibility_km,
            weather.uv_index,
        )

        if all(
            value is None
            for value in weather_values
        ):

            raise QWeatherResponseError(
                "实时天气响应缺少有效天气数据"
            )

        return weather

    # 4. 查询实时天气
    def get_current_weather(
        self,
        location: LocationInfo,
    ) -> CurrentWeatherInfo:

        # 4.1 校验地区参数
        if not isinstance(
            location,
            LocationInfo,
        ):

            raise ValueError(
                "必须传入有效的 LocationInfo"
            )

        # 4.2 构建请求路径
        path = self._build_path(
            location
        )

        # 4.3 请求参数
        params = {
            "lang": "zh",
            "localTime": "true",
        }

        # 4.4 请求和风天气
        payload = self._client.get(
            path,
            params=params,
        )

        # 4.5 记录数据获取时间
        fetched_at = datetime.now(
            timezone.utc
        )

        # 4.6 转换并返回天气数据
        return self._parse_weather(
            payload,
            location,
            fetched_at,
        )