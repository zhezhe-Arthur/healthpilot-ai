import logging

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.config import Settings, settings

from app.infrastructure.qweather_auth import (
    QWeatherError,
    QWeatherConfigurationError,
)

from app.infrastructure.qweather_client import (
    QWeatherClient,
)

from app.infrastructure.tavily_client import (
    TavilyClient,
    TavilyError,
)

from app.infrastructure.environment_cache import (
    EnvironmentCache,
    EnvironmentFetchResult,
)

from app.schemas.environment import (
    LocationInfo,
    LocationSearchResult,
    CurrentWeatherInfo,
    WeatherForecastInfo,
    AirQualityInfo,
    AirQualityForecastInfo,
    SunlightInfo,
    WeatherAlertsInfo,
    WebSearchResponse,
    EnvironmentContext,
)

from app.tools.environment.location import (
    LocationSearchTool,
)

from app.tools.environment.weather import (
    CurrentWeatherTool,
)

from app.tools.environment.forecast import (
    WeatherForecastTool,
)

from app.tools.environment.air_quality import (
    AirQualityTool,
)

from app.tools.environment.sunlight import (
    SunlightTool,
)

from app.tools.environment.weather_alert import (
    WeatherAlertTool,
)

from app.tools.environment.web_search import (
    WebSearchTool,
)


logger = logging.getLogger(__name__)


# 1. 环境聚合服务
class EnvironmentService:

    # 支持聚合的环境信息
    SUPPORTED_FIELDS = frozenset({
        "current_weather",
        "weather_forecast",
        "air_quality",
        "air_quality_forecast",
        "sunlight",
        "weather_alerts",
    })

    # 需要及时刷新的动态数据
    DYNAMIC_FIELDS = frozenset({
        "current_weather",
        "air_quality",
        "weather_alerts",
    })

    def __init__(
        self,
        qweather_client: QWeatherClient | None,
        tavily_client: TavilyClient | None,
        config: Settings | None = None,
    ) -> None:

        self._config = (
            settings if config is None else config
        )

        self._qweather_client = qweather_client

        self._cache = EnvironmentCache(
            self._config
        )

        # 创建应用级共享线程池
        self._executor = ThreadPoolExecutor(
            max_workers=5,
            thread_name_prefix="environment",
        )

        # 初始化和风天气工具
        if qweather_client is not None:

            self._location_tool = (
                LocationSearchTool(qweather_client)
            )

            self._weather_tool = (
                CurrentWeatherTool(qweather_client)
            )

            self._forecast_tool = (
                WeatherForecastTool(qweather_client)
            )

            self._air_quality_tool = (
                AirQualityTool(qweather_client)
            )

            self._sunlight_tool = (
                SunlightTool(qweather_client)
            )

            self._alert_tool = (
                WeatherAlertTool(qweather_client)
            )

        # 初始化互联网搜索工具
        self._web_search_tool = None

        if tavily_client is not None:

            self._web_search_tool = WebSearchTool(
                tavily_client,
                config=self._config,
            )

    # 2. 聚合区域环境信息
    def collect(
        self,
        location: LocationInfo,
        *,
        fields: set[str] | None = None,
        forecast_days: int = 7,
        refresh_dynamic: bool = False,
    ) -> EnvironmentContext:

        # 默认查询完整环境信息
        requested = (
            set(self.SUPPORTED_FIELDS)
            if fields is None
            else set(fields)
        )

        # 检查请求字段
        if not requested <= self.SUPPORTED_FIELDS:
            raise ValueError(
                "存在不支持的环境查询类型"
            )

        if (
            type(forecast_days) is not int
            or not 1 <= forecast_days <= 30
        ):
            raise ValueError(
                "天气预报天数必须在1至30之间"
            )

        if type(refresh_dynamic) is not bool:
            raise ValueError(
                "环境刷新参数不合法"
            )

        # 保存成功的数据
        data = {}

        # 保存失败的信息
        unavailable: dict[str, str] = {}

        # 和风天气服务未启用或初始化失败
        if self._qweather_client is None:

            return EnvironmentContext(
                location=location,
                assembled_at=datetime.now(
                    timezone.utc
                ),
                unavailable={
                    name: "QWeatherUnavailable"
                    for name in requested
                },
            )

        # 获取查询地点的当地日期
        local_date = datetime.now(
            ZoneInfo(location.timezone)
        ).date()

        # 构造区域公共缓存参数
        location_params = {
            "location_id": location.location_id,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "timezone": location.timezone,
        }

        # 3. 定义环境查询任务
        jobs = {

            "current_weather": (
                "current_weather",
                CurrentWeatherInfo,
                location_params,
                lambda: self._weather_tool
                .get_current_weather(location),
            ),

            "weather_forecast": (
                "weather_forecast",
                WeatherForecastInfo,
                {
                    **location_params,
                    "days": forecast_days,
                    "local_date": local_date.isoformat(),
                },
                lambda: self._forecast_tool
                .get_forecast(
                    location,
                    days=forecast_days,
                ),
            ),

            "air_quality": (
                "air_quality",
                AirQualityInfo,
                location_params,
                lambda: self._air_quality_tool
                .get_current_air_quality(location),
            ),

            "air_quality_forecast": (
                "air_quality_forecast",
                AirQualityForecastInfo,
                {
                    **location_params,
                    "local_date": local_date.isoformat(),
                },
                lambda: self._air_quality_tool
                .get_forecast(location),
            ),

            "weather_alerts": (
                "weather_alert",
                WeatherAlertsInfo,
                location_params,
                lambda: self._alert_tool
                .get_current_alerts(location),
            ),
        }

        # 4. 并发提交查询任务
        futures = {}

        for name, job in jobs.items():

            if name not in requested:
                continue

            kind, model, params, loader = job

            force_refresh = (
                refresh_dynamic
                and name in self.DYNAMIC_FIELDS
            )

            futures[name] = self._executor.submit(
                self._cache.load,
                kind,
                params,
                model,
                loader,
                force_refresh=force_refresh,
            )

        # 5. 收集并发执行结果
        for name, future in futures.items():

            result = future.result()

            if result.available:

                data[name] = result.data

            else:

                unavailable[name] = (
                    result.error
                    or "EnvironmentUnavailable"
                )

        # 6. 获取日照信息
        if "sunlight" in requested:

            forecast = data.get(
                "weather_forecast"
            )

            sunlight = None

            # 优先复用天气预报的日出日落数据
            if forecast is not None:

                try:

                    sunlight = (
                        self._sunlight_tool
                        .from_forecast(
                            location,
                            forecast,
                        )
                    )

                except (
                    QWeatherError,
                    ValidationError,
                ) as exc:

                    logger.warning(
                        "提取天气预报日照信息失败：%s",
                        type(exc).__name__,
                    )

            if sunlight:

                data["sunlight"] = sunlight

            else:

                # 没有可复用的数据时，
                # 独立查询当地当天日照信息
                result = self._cache.load(
                    "sunlight",
                    {
                        **location_params,
                        "target_date": (
                            local_date.isoformat()
                        ),
                    },
                    SunlightInfo,
                    lambda: self._sunlight_tool
                    .get_sunlight(
                        location,
                        target_date=local_date,
                    ),
                )

                if result.available:

                    data["sunlight"] = [
                        result.data
                    ]

                else:

                    unavailable["sunlight"] = (
                        result.error
                        or "SunlightUnavailable"
                    )

        # 7. 构建完整环境上下文
        return EnvironmentContext(

            location=location,

            assembled_at=datetime.now(
                timezone.utc
            ),

            unavailable=unavailable,

            **data,
        )

    # 8. 地理位置搜索
    def search_location(
        self,
        query: str,
        *,
        country_code: str | None = None,
        administrative_area: str | None = None,
        max_results: int = 5,
    ) -> LocationSearchResult:

        if self._qweather_client is None:

            raise QWeatherConfigurationError(
                "地理位置查询服务不可用"
            )

        # 地理位置搜索不使用 Redis 缓存
        return self._location_tool.search(
            query,
            country_code=country_code,
            administrative_area=administrative_area,
            max_results=max_results,
        )

    # 9. 互联网信息搜索
    def search_web(
        self,
        query: str,
        *,
        authoritative_only: bool = True,
        max_results: int | None = None,
        shared_search: bool = False,
    ) -> EnvironmentFetchResult[WebSearchResponse]:

        if self._web_search_tool is None:

            return EnvironmentFetchResult(
                data=None,
                error="TavilyUnavailable",
            )

        # 在查询缓存之前校验请求参数
        if not isinstance(query, str):

            raise ValueError(
                "搜索关键词必须为字符串"
            )

        query = query.strip()

        if (
            not query
            or len(query) > WebSearchTool.MAX_QUERY_LENGTH
        ):
            raise ValueError(
                "搜索关键词不合法"
            )

        if (
            type(authoritative_only) is not bool
            or type(shared_search) is not bool
        ):
            raise ValueError(
                "搜索模式参数不合法"
            )

        limit = (
            self._config.tavily_max_results
            if max_results is None
            else max_results
        )

        if (
            type(limit) is not int
            or not 1 <= limit
            <= WebSearchTool.MAX_RESULTS_LIMIT
        ):
            raise ValueError(
                "搜索结果数量不合法"
            )

        return self._cache.load(

            "web_search",

            {
                "query": query,
                "max_results": limit,
                "authoritative_only": authoritative_only,
                "domains": (
                    list(WebSearchTool.HEALTH_DOMAINS)
                    if authoritative_only
                    else []
                ),
            },

            WebSearchResponse,

            lambda: self._web_search_tool.search(
                query,
                authoritative_only=authoritative_only,
                max_results=limit,
            ),

            shared_search=shared_search,
        )

    # 10. 释放共享线程池
    def close(self) -> None:

        self._executor.shutdown(
            wait=True,
            cancel_futures=True,
        )


# 11. 环境服务资源管理器
@contextmanager
def open_environment_service(
    config: Settings | None = None,
):

    config = settings if config is None else config

    with ExitStack() as stack:

        qweather_client = None
        tavily_client = None

        # 初始化和风天气 Client
        if config.qweather_enabled:

            try:

                qweather_client = stack.enter_context(
                    QWeatherClient(config=config)
                )

            except QWeatherError as exc:

                logger.warning(
                    "和风天气初始化失败：%s",
                    type(exc).__name__,
                )

        # 初始化 Tavily Client
        if config.tavily_enabled:

            try:

                tavily_client = stack.enter_context(
                    TavilyClient(config=config)
                )

            except TavilyError as exc:

                logger.warning(
                    "Tavily 初始化失败：%s",
                    type(exc).__name__,
                )

        # 创建环境聚合服务
        service = EnvironmentService(
            qweather_client=qweather_client,
            tavily_client=tavily_client,
            config=config,
        )

        # 应先关闭工作线程池，再关闭HTTP Client
        stack.callback(service.close)

        yield service