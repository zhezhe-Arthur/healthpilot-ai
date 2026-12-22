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
    AirQualityIndex,
    AirPollutantInfo,
    AirQualityInfo,
    DailyAirQualityInfo,
    AirQualityForecastInfo,
)

from app.tools.environment.normalization import (
    read_object,
    read_number,
    read_text,
    parse_metadata_source,
)


# 1. 空气质量查询工具
class AirQualityTool:
    """
    空气质量查询工具。

    支持：
        1. 实时空气质量查询。
        2. 多日空气质量预报。
        3. 空气质量指数标准化。
        4. 污染物浓度数据转换。

    不负责：
        1. 自行计算 AQI。
        2. 推测未知日期的空气质量。
        3. 生成医疗结论。
    """

    # 实时空气质量接口
    CURRENT_PATH = "/airquality/v1/current"

    # 每日空气质量预报接口
    FORECAST_PATH = "/airquality/v1/daily"

    def __init__(
        self,
        client: QWeatherClient,
    ):

        self._client = client

    # 2. 构建请求路径
    @staticmethod
    def _build_path(
        base_path: str,
        location: LocationInfo,
    ) -> str:

        if not isinstance(
            location,
            LocationInfo,
        ):

            raise ValueError(
                "必须传入有效的 LocationInfo"
            )

        latitude = (
            f"{location.latitude:.2f}"
        )

        longitude = (
            f"{location.longitude:.2f}"
        )

        return (
            f"{base_path}"
            f"/{latitude}/{longitude}"
        )

    # 3. 解析时间
    @staticmethod
    def _parse_datetime(
        raw: object,
    ) -> datetime:

        value = read_text(raw)

        if value is None:

            raise QWeatherResponseError(
                "空气质量预报缺少时间字段"
            )

        try:

            result = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

        except ValueError:

            raise QWeatherResponseError(
                "空气质量时间格式不合法"
            ) from None

        # 必须包含明确时区
        if (
            result.tzinfo is None
            or result.utcoffset() is None
        ):

            raise QWeatherResponseError(
                "空气质量时间缺少时区"
            )

        return result

    # 4. 解析单条 AQI 数据
    @staticmethod
    def _parse_index(
        raw: object,
    ) -> AirQualityIndex:

        item = read_object(raw)

        # 空气质量指数标准编码
        standard_code = read_text(
            item.get("code")
        )

        # 空气质量指数
        aqi = read_number(
            item.get("aqi")
        )

        if (
            standard_code is None
            or aqi is None
        ):

            raise QWeatherResponseError(
                "空气质量指数缺少必要字段"
            )

        # 首要污染物
        primary_pollutant = read_object(
            item.get("primaryPollutant")
        )

        try:

            return AirQualityIndex(

                standard_code=standard_code,

                standard_name=read_text(
                    item.get("name")
                ),

                aqi=aqi,

                aqi_display=read_text(
                    item.get("aqiDisplay")
                ),

                level=read_text(
                    item.get("level")
                ),

                category=read_text(
                    item.get("category")
                ),

                primary_pollutant=read_text(
                    primary_pollutant.get("code")
                ),
            )

        except ValidationError:

            raise QWeatherResponseError(
                "空气质量指数数据不合法"
            ) from None

    # 5. 解析污染物数据
    @staticmethod
    def _parse_pollutant(
        raw: object,
    ) -> AirPollutantInfo:

        item = read_object(raw)

        code = read_text(
            item.get("code")
        )

        if code is None:

            raise QWeatherResponseError(
                "污染物缺少唯一编码"
            )

        name = read_text(
            item.get("name")
        ) or code

        # 污染物浓度对象
        concentration = read_object(
            item.get("concentration")
        )

        # 浓度数值
        value = read_number(
            concentration.get("value")
        )

        # 浓度单位
        unit = read_text(
            concentration.get("unit")
        )

        # 有数值时必须有对应单位
        if value is not None and unit is None:

            raise QWeatherResponseError(
                "污染物浓度缺少计量单位"
            )

        try:

            return AirPollutantInfo(

                code=code,

                name=name,

                concentration=value,

                unit=unit,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "污染物浓度数据不合法"
            ) from None

    # 6. 解析 AQI 列表
    def _parse_indexes(
        self,
        raw: object,
    ) -> list[AirQualityIndex]:

        if not isinstance(raw, list):

            raise QWeatherResponseError(
                "空气质量指数列表格式不合法"
            )

        indexes: list[AirQualityIndex] = []

        seen_codes: set[str] = set()

        for item in raw:

            index = self._parse_index(item)

            # 不允许相同标准重复出现
            if index.standard_code in seen_codes:

                raise QWeatherResponseError(
                    "空气质量指数标准重复"
                )

            seen_codes.add(
                index.standard_code
            )

            indexes.append(index)

        return indexes

    # 7. 解析污染物列表
    def _parse_pollutants(
        self,
        raw: object,
    ) -> list[AirPollutantInfo]:

        if not isinstance(raw, list):

            raise QWeatherResponseError(
                "污染物列表格式不合法"
            )

        pollutants: list[AirPollutantInfo] = []

        seen_codes: set[str] = set()

        for item in raw:

            pollutant = self._parse_pollutant(
                item
            )

            # 不允许同一污染物重复出现
            if pollutant.code in seen_codes:

                raise QWeatherResponseError(
                    "污染物编码重复"
                )

            seen_codes.add(
                pollutant.code
            )

            pollutants.append(pollutant)

        return pollutants

    # 8. 统一解析空气质量数据
    def _parse_air_quality(
        self,
        payload: dict[str, Any],
    ) -> tuple[
        list[AirQualityIndex],
        list[AirPollutantInfo],
    ]:

        indexes = self._parse_indexes(
            payload.get("indexes")
        )

        pollutants = self._parse_pollutants(
            payload.get("pollutants")
        )

        # 至少具有 AQI 或有效污染物浓度
        if (
            not indexes
            and not any(
                item.concentration is not None
                for item in pollutants
            )
        ):

            raise QWeatherResponseError(
                "没有有效空气质量数据"
            )

        return indexes, pollutants

    # 9. 实时空气质量查询
    def get_current_air_quality(
        self,
        location: LocationInfo,
    ) -> AirQualityInfo:

        path = self._build_path(
            self.CURRENT_PATH,
            location,
        )

        # 请求实时数据
        payload = self._client.get(

            path,

            params={
                "lang": "zh",
            },
        )

        fetched_at = datetime.now(
            timezone.utc
        )

        # 数据来源
        source = parse_metadata_source(
            payload,
            fetched_at,
        )

        # 统一解析 AQI 和污染物
        indexes, pollutants = (
            self._parse_air_quality(
                payload
            )
        )

        # 构建标准实时空气质量数据
        try:

            return AirQualityInfo(

                location_id=(
                    location.location_id
                ),

                # 当前接口没有明确提供观测时间
                observed_at=None,

                indexes=indexes,

                pollutants=pollutants,

                source=source,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "实时空气质量数据不合法"
            ) from None

    # 10. 解析单日空气质量预报
    def _parse_daily(
        self,
        raw: object,
        location_timezone: ZoneInfo,
    ) -> DailyAirQualityInfo:

        day = read_object(raw)

        # 预报开始时间
        start_at = self._parse_datetime(
            day.get("forecastStartTime")
        )

        # 预报结束时间
        end_at = self._parse_datetime(
            day.get("forecastEndTime")
        )

        # 转换为地区当地时间
        local_start = start_at.astimezone(
            location_timezone
        )

        local_end = end_at.astimezone(
            location_timezone
        )

        # 复用空气质量解析逻辑
        indexes, pollutants = (
            self._parse_air_quality(day)
        )

        try:

            return DailyAirQualityInfo(

                forecast_date=(
                    local_start.date()
                ),

                forecast_start_at=local_start,

                forecast_end_at=local_end,

                indexes=indexes,

                pollutants=pollutants,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "每日空气质量预报数据不合法"
            ) from None

    # 11. 多日空气质量预报查询
    def get_forecast(
        self,
        location: LocationInfo,
    ) -> AirQualityForecastInfo:

        path = self._build_path(
            self.FORECAST_PATH,
            location,
        )

        # 加载地区时区
        try:

            location_timezone = ZoneInfo(
                location.timezone
            )

        except (
            ZoneInfoNotFoundError,
            ValueError,
        ):

            raise QWeatherResponseError(
                "空气质量查询地区时区不合法"
            ) from None

        # 请求每日空气质量预报
        payload = self._client.get(

            path,

            params={
                "lang": "zh",
            },
        )

        fetched_at = datetime.now(
            timezone.utc
        )

        source = parse_metadata_source(
            payload,
            fetched_at,
        )

        # 获取每日预报列表
        raw_days = payload.get("days")

        if (
            not isinstance(raw_days, list)
            or not 1 <= len(raw_days) <= 7
        ):

            raise QWeatherResponseError(
                "空气质量预报列表不合法"
            )

        daily: list[DailyAirQualityInfo] = []

        seen_dates = set()

        # 逐条解析实际返回的日期
        for raw_day in raw_days:

            day = self._parse_daily(
                raw_day,
                location_timezone,
            )

            if day.forecast_date in seen_dates:

                raise QWeatherResponseError(
                    "空气质量预报存在重复日期"
                )

            seen_dates.add(
                day.forecast_date
            )

            daily.append(day)

        # 按照日期升序排列
        daily.sort(
            key=lambda item: item.forecast_date
        )

        try:

            return AirQualityForecastInfo(

                location_id=(
                    location.location_id
                ),

                source=source,

                daily=daily,
            )

        except ValidationError:

            raise QWeatherResponseError(
                "空气质量预报结果不合法"
            ) from None