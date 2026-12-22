from datetime import date
from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator,
)


# 1. 环境数据基础模型
class EnvironmentBaseModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


# 2. 数据来源
class SourceInfo(EnvironmentBaseModel):
    """环境数据或搜索结果的来源信息。"""

    # 数据提供商
    provider: Literal["qweather", "tavily"]

    # 系统获取数据的时间
    fetched_at: AwareDatetime

    # 数据提供商更新时间
    updated_at: AwareDatetime | None = None

    # 数据来源链接
    source_url: HttpUrl | None = None

    # 数据来源及归因声明
    attributions: list[str] = Field(
        default_factory=list,
    )

    # 数据许可信息
    licenses: list[str] = Field(
        default_factory=list,
    )


# 3. 基于地理位置的环境数据
class LocatedEnvironmentData(EnvironmentBaseModel):
    """所有区域环境查询结果的公共字段。"""

    location_id: str = Field(
        min_length=1,
        max_length=64,
    )

    source: SourceInfo


# 4. 地理位置
class LocationInfo(EnvironmentBaseModel):
    """用户选择的城市或行政区域。"""

    # 地区唯一标识
    location_id: str = Field(
        min_length=1,
        max_length=64,
    )

    # 地区名称
    name: str = Field(
        min_length=1,
        max_length=100,
    )

    # 国家或地区名称
    country: str = Field(
        min_length=1,
        max_length=100,
    )

    # 国家编码，例如 CN
    country_code: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{2}$",
    )

    # 一级行政区域，例如广东省
    province: str | None = None

    # 上级行政区域，例如深圳市
    administrative_area: str | None = None

    # 地区中心纬度
    latitude: float = Field(
        ge=-90,
        le=90,
    )

    # 地区中心经度
    longitude: float = Field(
        ge=-180,
        le=180,
    )

    # IANA 时区，例如 Asia/Shanghai
    timezone: str = Field(
        min_length=1,
        max_length=100,
    )


class LocationSearchResult(EnvironmentBaseModel):
    """地理位置搜索结果。"""

    locations: list[LocationInfo] = Field(
        default_factory=list,
    )

    source: SourceInfo



# 5. 实时天气
class CurrentWeatherInfo(LocatedEnvironmentData):
    """指定地区的实时天气数据。"""

    # 实时天气数据对应时间
    observed_at: AwareDatetime | None = None

    # 天气描述，例如晴、多云、小雨
    condition: str | None = None

    # 当前温度（摄氏度）
    temperature_c: float | None = None

    # 体感温度（摄氏度）
    feels_like_c: float | None = None

    # 相对湿度（百分比）
    humidity_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    # 风向
    wind_direction: str | None = None

    # 风速（公里/小时）
    wind_speed_kmh: float | None = Field(
        default=None,
        ge=0,
    )

    # 最近一小时累计降水量（毫米）
    precipitation_mm: float | None = Field(
        default=None,
        ge=0,
    )

    # 海平面气压（百帕）
    pressure_hpa: float | None = Field(
        default=None,
        gt=0,
    )

    # 云量（百分比）
    cloud_cover_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    # 能见度（公里）
    visibility_km: float | None = Field(
        default=None,
        ge=0,
    )

    # 紫外线指数
    uv_index: float | None = Field(
        default=None,
        ge=0,
    )


# 6.1 天气预报时段
class WeatherPeriodInfo(EnvironmentBaseModel):
    """
    指定时段的天气预报。

    用于描述白天或夜间的数据。
    """
    # 预报开始时间
    forecast_start_at: AwareDatetime

    # 预报结束时间
    forecast_end_at: AwareDatetime

    # 天气现象
    condition: str | None = None

    # 相对湿度（百分比）
    humidity_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    # 降水概率（百分比）
    precipitation_probability: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    # 时段累计降水量（毫米）
    precipitation_mm: float | None = Field(
        default=None,
        ge=0,
    )

    # 风速（公里/小时）
    wind_speed_kmh: float | None = Field(
        default=None,
        ge=0,
    )

    # 云量（百分比）
    cloud_cover_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )

    # 校验预报时间范围
    @model_validator(mode="after")
    def validate_time_range(self):

        if (
            self.forecast_end_at.timestamp()
            <= self.forecast_start_at.timestamp()
        ):

            raise ValueError(
                "预报结束时间必须晚于开始时间"
            )

        return self



# 6.2 每日天气预报
class DailyWeatherInfo(EnvironmentBaseModel):
    """指定地区某一天的天气预报。"""

    # 地区当地日期
    forecast_date: date

    # 每日预报开始时间
    forecast_start_at: AwareDatetime

    # 每日预报结束时间
    forecast_end_at: AwareDatetime

    # 最高温度（摄氏度）
    temperature_max_c: float | None = None

    # 最低温度（摄氏度）
    temperature_min_c: float | None = None

    # 日出时间
    sunrise: AwareDatetime | None = None

    # 日落时间
    sunset: AwareDatetime | None = None

    # 当日最大紫外线指数
    uv_index: float | None = Field(
        default=None,
        ge=0,
    )

    # 白天预报
    daytime: WeatherPeriodInfo | None = None

    # 夜间预报
    nighttime: WeatherPeriodInfo | None = None

    # 校验预报数据
    @model_validator(mode="after")
    def validate_forecast(self):

        # 校验时间范围
        if (
            self.forecast_end_at.timestamp()
            <= self.forecast_start_at.timestamp()
        ):

            raise ValueError(
                "每日预报时间范围不合法"
            )

        # 校验温度范围
        if (
            self.temperature_max_c is not None
            and self.temperature_min_c is not None
            and self.temperature_max_c
            < self.temperature_min_c
        ):

            raise ValueError(
                "最高温度不能低于最低温度"
            )

        return self


class WeatherForecastInfo(LocatedEnvironmentData):
    """多日天气预报。"""

    daily: list[DailyWeatherInfo] = Field(
        min_length=1,
        max_length=30,
    )

# 7. 空气质量指数
class AirQualityIndex(EnvironmentBaseModel):

    # AQI 标准编码
    standard_code: str

    # AQI 标准名称
    standard_name: str | None = None

    # 空气质量指数
    aqi: float = Field(
        ge=0,
    )

    # 官方展示值
    aqi_display: str | None = None

    # 空气质量等级
    level: str | None = None

    # 空气质量类别
    category: str | None = None

    # 首要污染物编码
    primary_pollutant: str | None = None



# 8. 污染物浓度
class AirPollutantInfo(EnvironmentBaseModel):

    # 例如 pm2p5、pm10、o3
    code: str

    # 污染物名称
    name: str

    # 污染物浓度
    concentration: float | None = Field(
        default=None,
        ge=0,
    )

    # 浓度单位
    unit: str | None = None



# 9. 实时空气质量
class AirQualityInfo(LocatedEnvironmentData):

    # 空气质量数据时间
    observed_at: AwareDatetime | None = None

    # 不同标准的空气质量指数
    indexes: list[AirQualityIndex] = Field(
        default_factory=list,
    )

    # 各种污染物浓度
    pollutants: list[AirPollutantInfo] = Field(
        default_factory=list,
    )

# 9.1 每日空气质量预报
class DailyAirQualityInfo(EnvironmentBaseModel):
    """指定地区某一天的空气质量预报。"""

    # 地区当地日期
    forecast_date: date

    # 预报开始时间
    forecast_start_at: AwareDatetime

    # 预报结束时间
    forecast_end_at: AwareDatetime

    # 空气质量指数列表
    indexes: list[AirQualityIndex] = Field(
        default_factory=list,
    )

    # 污染物浓度列表
    pollutants: list[AirPollutantInfo] = Field(
        default_factory=list,
    )

    # 校验预报时间范围
    @model_validator(mode="after")
    def validate_time_range(self):

        if (
            self.forecast_end_at.timestamp()
            <= self.forecast_start_at.timestamp()
        ):

            raise ValueError(
                "空气质量预报时间范围不合法"
            )

        return self


# 9.2 多日空气质量预报
class AirQualityForecastInfo(LocatedEnvironmentData):
    """
    多日空气质量预报。

    根据第三方服务实际返回的日期保存，
    不要求固定返回7天。
    """

    daily: list[DailyAirQualityInfo] = Field(
        min_length=1,
        max_length=7,
    )


# 10. 日照信息
class SunlightInfo(LocatedEnvironmentData):

    # 地区当地日期
    local_date: date

    # 日出时间
    sunrise: AwareDatetime | None = None

    # 日落时间
    sunset: AwareDatetime | None = None

    # 理论白昼时长（分钟）
    daylight_minutes: int | None = Field(
        default=None,
        ge=0,
        le=1440,
    )

    # 实际或预报日照时长（分钟）
    sunshine_minutes: int | None = Field(
        default=None,
        ge=0,
        le=1440,
    )

class WeatherAlertInfo(EnvironmentBaseModel):
    """单条气象灾害预警信息。"""

    # 预警唯一标识
    alert_id: str

    # 预警标题
    headline: str

    # 灾害类型
    event_type: str

    # 灾害类型代码
    event_code: str | None = None

    # 发布机构
    sender: str | None = None

    # 预警消息性质
    message_type: Literal[
        "alert",
        "update",
        "cancel",
        "unknown",
    ] = "unknown"

    # 被当前消息更新或取消的预警ID
    supersedes: list[str] = Field(
        default_factory=list
    )

    # 严重程度
    severity: Literal[
        "unknown",
        "minor",
        "moderate",
        "severe",
        "extreme",
    ] = "unknown"

    # 紧迫程度
    urgency: Literal[
        "immediate",
        "expected",
        "future",
        "past",
        "unknown",
    ] = "unknown"

    # 预警颜色
    color: str | None = None

    # 发布时间
    issued_at: AwareDatetime | None = None

    # 生效时间
    effective_at: AwareDatetime | None = None

    # 灾害预计开始时间
    onset_at: AwareDatetime | None = None

    # 预警失效时间
    expires_at: AwareDatetime | None = None

    # 预警详细描述
    description: str | None = None

    # 官方防御指南
    instruction: str | None = None


class WeatherAlertsInfo(LocatedEnvironmentData):
    """指定区域的气象灾害预警查询结果。"""

    alerts: list[WeatherAlertInfo] = Field(
        default_factory=list
    )


# 12. 单条互联网搜索结果
class WebSearchResult(EnvironmentBaseModel):

    # 网页标题
    title: str

    # 网页地址
    url: HttpUrl

    # 搜索结果摘要
    content: str = Field(
        max_length=6000,
    )

    # 搜索相关性评分
    score: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )


# 13. 互联网搜索响应
class WebSearchResponse(EnvironmentBaseModel):

    results: list[WebSearchResult] = Field(
        default_factory=list,
        max_length=10,
    )

    source: SourceInfo

# 14. 统一环境上下文
class EnvironmentContext(EnvironmentBaseModel):
    """
    健康咨询和健康规划所需的环境信息。

    允许部分数据暂时不可用。
    """

    # 用户选择的地区
    location: LocationInfo

    # 实时天气
    current_weather: CurrentWeatherInfo | None = None

    # 未来天气预报
    weather_forecast: WeatherForecastInfo | None = None

    # 空气质量
    air_quality: AirQualityInfo | None = None

    # 未来空气质量预报
    air_quality_forecast: (
            AirQualityForecastInfo | None
    ) = None

    # 日照信息
    sunlight: list[SunlightInfo] | None = None

    # 气象灾害预警
    weather_alerts: WeatherAlertsInfo | None = None

    # 环境上下文组装时间
    assembled_at: AwareDatetime

    # 已请求但无法获取的环境数据
    unavailable: dict[str, str] = Field(
        default_factory=dict
    )

    # 防止不同地区的数据被错误聚合
    @model_validator(mode="after")
    def validate_location_consistency(self):

        expected_id = self.location.location_id

        items = [
            self.current_weather,
            self.weather_forecast,
            self.air_quality,
            self.air_quality_forecast,
            self.weather_alerts,
        ]

        items.extend(self.sunlight or [])

        for item in items:

            if (
                item is not None
                and item.location_id != expected_id
            ):
                raise ValueError(
                    "环境数据地区标识不一致"
                )

        return self