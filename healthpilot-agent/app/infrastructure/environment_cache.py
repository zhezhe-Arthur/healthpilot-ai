import hashlib
import json
import logging

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import Settings, settings

from app.infrastructure.cache import (
    build_cache_key,
    get_or_load,
    invalidate_cache_entry,
)

from app.infrastructure.singleflight import (
    SingleFlightTimeoutError,
)

from app.infrastructure.qweather_auth import (
    QWeatherError,
)

from app.infrastructure.tavily_client import (
    TavilyError,
)


logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


# 1. 环境数据异常
class EnvironmentDataError(RuntimeError):
    """环境数据结构或时效不合法。"""


# 2. 统一环境查询结果
@dataclass(frozen=True)
class EnvironmentFetchResult(Generic[T]):

    # 查询成功时的数据
    data: T | None

    # 查询失败时的错误类型
    error: str | None = None

    @property
    def available(self) -> bool:
        """判断环境数据是否可用。"""

        return self.data is not None


# 3. 环境数据缓存服务
class EnvironmentCache:

    def __init__(
        self,
        config: Settings | None = None,
    ) -> None:

        self._config = (
            settings if config is None else config
        )

        # 各类环境数据的缓存有效期
        self._ttl_mapping = {

            "current_weather":
                self._config.environment_current_weather_ttl,

            "weather_forecast":
                self._config.environment_weather_forecast_ttl,

            "air_quality":
                self._config.environment_air_quality_ttl,

            "air_quality_forecast":
                self._config.environment_air_quality_forecast_ttl,

            "sunlight":
                self._config.environment_sunlight_ttl,

            "weather_alert":
                self._config.environment_weather_alert_ttl,

            "web_search":
                self._config.environment_web_search_ttl,
        }

    # 4. 构建环境数据缓存 Key
    @staticmethod
    def build_key(
        kind: str,
        params: dict,
    ) -> str:

        # 将参数转换成稳定的 JSON
        normalized = json.dumps(
            params,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

        # 创建参数摘要
        digest = hashlib.sha256(
            normalized.encode("utf-8")
        ).hexdigest()

        # 复用现有缓存命名规范
        return build_cache_key(
            "environment",
            "v1",
            kind,
            digest,
        )

    # 5. 获取环境数据
    def load(
        self,
        kind: str,
        params: dict,
        model: type[T],
        loader: Callable[[], T],
        *,
        force_refresh: bool = False,
        shared_search: bool = False,
    ) -> EnvironmentFetchResult[T]:

        # 检查数据类型
        if kind not in self._ttl_mapping:
            raise ValueError(
                "不支持的环境数据缓存类型"
            )

        ttl = self._ttl_mapping[kind]

        expected_location_id = params.get(
            "location_id"
        )

        # 定义真实的数据加载函数
        def fetch() -> T:

            result = loader()

            if not isinstance(result, model):
                raise EnvironmentDataError(
                    "环境数据类型不合法"
                )

            self._validate_data(
                result,
                ttl,
                expected_location_id,
            )

            return result

        try:

            # 6. 判断是否允许使用缓存
            use_cache = (
                self._config.environment_cache_enabled
                and not force_refresh
            )

            # 私人或未经确认的搜索不使用共享缓存
            if (
                kind == "web_search"
                and not shared_search
            ):
                use_cache = False

            # 禁用缓存或要求强制刷新
            if not use_cache:

                return EnvironmentFetchResult(
                    data=fetch()
                )

            key = self.build_key(
                kind,
                params,
            )

            # 7. 将 Pydantic 对象转为 JSON 兼容字典
            def load_json() -> dict:

                result = fetch()

                return result.model_dump(
                    mode="json"
                )

            # 8. 复用原有 Cache Aside 和 SingleFlight
            raw = get_or_load(
                key,
                load_json,
                ttl=ttl,
                cache_none=False,
            )

            # 9. 恢复 Pydantic 对象
            try:

                result = model.model_validate(
                    raw
                )

                self._validate_data(
                    result,
                    ttl,
                    expected_location_id,
                )

            except (
                ValidationError,
                EnvironmentDataError,
            ):

                logger.warning(
                    "环境缓存数据失效：%s",
                    kind,
                )

                # 删除损坏或过期的缓存
                invalidate_cache_entry(key)

                # 直接回退到真实数据源
                result = fetch()

            return EnvironmentFetchResult(
                data=result
            )

        # 10. 处理第三方服务异常
        except (
            QWeatherError,
            TavilyError,
            SingleFlightTimeoutError,
            EnvironmentDataError,
            ValidationError,
        ) as exc:

            logger.warning(
                "环境数据查询失败：%s，异常类型：%s",
                kind,
                type(exc).__name__,
            )

            return EnvironmentFetchResult(
                data=None,
                error=type(exc).__name__,
            )

    # 11. 校验环境数据时效
    @staticmethod
    def _validate_data(
        result: BaseModel,
        ttl: int,
        expected_location_id: str | None,
    ) -> None:

        # 检查地点是否一致
        if expected_location_id is not None:

            actual_location_id = getattr(
                result,
                "location_id",
                None,
            )

            if actual_location_id != expected_location_id:

                raise EnvironmentDataError(
                    "环境数据所属区域不一致"
                )

        # 检查数据来源
        source = getattr(
            result,
            "source",
            None,
        )

        if source is None:
            raise EnvironmentDataError(
                "环境数据缺少来源信息"
            )

        fetched_at = getattr(
            source,
            "fetched_at",
            None,
        )

        # 必须为带时区的时间
        if (
            not isinstance(fetched_at, datetime)
            or fetched_at.utcoffset() is None
        ):
            raise EnvironmentDataError(
                "环境数据获取时间不合法"
            )

        # 计算数据获取至今的时间
        age_seconds = (
            datetime.now(timezone.utc)
            - fetched_at
        ).total_seconds()

        if not 0 <= age_seconds < ttl:

            raise EnvironmentDataError(
                "环境数据已过期或时间异常"
            )

    # 12. 主动删除指定环境缓存
    def invalidate(
        self,
        kind: str,
        params: dict,
    ) -> bool:

        if kind not in self._ttl_mapping:
            raise ValueError(
                "不支持的环境数据缓存类型"
            )

        key = self.build_key(
            kind,
            params,
        )

        return invalidate_cache_entry(key)