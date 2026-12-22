import re

from datetime import datetime, timezone
from typing import Any

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError,
)

from pydantic import ValidationError

from app.infrastructure.qweather_client import (
    QWeatherClient,
    QWeatherAPIError,
    QWeatherResponseError,
)

from app.schemas.environment import (
    LocationInfo,
    LocationSearchResult,
    SourceInfo,
)


# 1. 地理位置搜索工具
class LocationSearchTool:
    """
    地理位置搜索工具。

    主要职责：
        1. 校验地区名称。
        2. 调用和风天气 GeoAPI。
        3. 转换地理位置数据。
        4. 返回标准化搜索结果。

    不负责：
        1. 自动获取用户定位。
        2. 自动选择用户所在区域。
        3. 修改用户健康画像。
    """

    # 地理位置搜索接口
    SEARCH_PATH = "/geo/v2/city/lookup"

    def __init__(
        self,
        client: QWeatherClient,
    ):

        self._client = client

    # 2. 校验地区名称
    @staticmethod
    def _validate_location_name(
        value: str,
    ) -> str:

        if not isinstance(value, str):

            raise ValueError(
                "地区名称必须为字符串"
            )

        value = value.strip()

        if not 1 <= len(value) <= 100:

            raise ValueError(
                "地区名称长度必须在1到100之间"
            )

        # 至少包含一个文字字符
        # 不接受纯数字、坐标等输入
        if not any(
            char.isalpha()
            for char in value
        ):

            raise ValueError(
                "请输入有效的城市或行政区域名称"
            )

        # 限制输入字符范围
        if not all(
            char.isalnum()
            or char in " -.'’·"
            for char in value
        ):

            raise ValueError(
                "地区名称包含不支持的字符"
            )

        return value

    # 3. 校验国家编码
    @staticmethod
    def _validate_country_code(
        country_code: str | None,
    ) -> str | None:

        if country_code is None:
            return None

        if not isinstance(country_code, str):

            raise ValueError(
                "国家编码必须为字符串"
            )

        country_code = (
            country_code.strip().upper()
        )

        if re.fullmatch(
            r"[A-Z]{2}",
            country_code,
        ) is None:

            raise ValueError(
                "国家编码必须为两个英文字母"
            )

        return country_code

    # 4. 转换地区数据
    @staticmethod
    def _parse_location(
        raw: dict[str, Any],
        country_code: str | None,
    ) -> LocationInfo:

        if not isinstance(raw, dict):

            raise QWeatherResponseError(
                "地理位置数据结构不合法"
            )

        try:

            location = LocationInfo(

                # 地区 ID
                location_id=raw["id"],

                # 地区名称
                name=raw["name"],

                # 国家名称
                country=raw["country"],

                # 国家编码来自查询范围
                country_code=country_code,

                # 一级行政区域
                province=raw.get("adm1") or None,

                # 上级行政区域
                administrative_area=(
                    raw.get("adm2") or None
                ),

                # 纬度
                latitude=raw["lat"],

                # 经度
                longitude=raw["lon"],

                # 所在区域时区
                timezone=raw["tz"],
            )

            # 校验时区是否可以正常使用
            ZoneInfo(location.timezone)

            return location

        except (
            KeyError,
            ValueError,
            TypeError,
            ValidationError,
            ZoneInfoNotFoundError,
        ):

            raise QWeatherResponseError(
                "地理位置数据字段不合法"
            ) from None

    # 5. 转换数据来源信息
    @staticmethod
    def _parse_source(
        payload: dict[str, Any],
        fetched_at: datetime,
    ) -> SourceInfo:

        refer = payload.get("refer")

        if refer is None:
            refer = {}

        if not isinstance(refer, dict):

            raise QWeatherResponseError(
                "地理位置数据来源格式不合法"
            )

        try:

            return SourceInfo(

                provider="qweather",

                fetched_at=fetched_at,

                attributions=(
                    refer.get("sources") or []
                ),

                licenses=(
                    refer.get("license") or []
                ),
            )

        except ValidationError:

            raise QWeatherResponseError(
                "地理位置来源信息不合法"
            ) from None

    # 6. 搜索地理位置
    def search(
        self,
        query: str,
        *,
        country_code: str | None = None,
        administrative_area: str | None = None,
        max_results: int = 5,
    ) -> LocationSearchResult:

        # 6.1 校验地区名称
        query = self._validate_location_name(
            query
        )

        # 6.2 校验国家编码
        country_code = (
            self._validate_country_code(
                country_code
            )
        )

        # 6.3 校验搜索数量
        if (
            type(max_results) is not int
            or not 1 <= max_results <= 20
        ):

            raise ValueError(
                "搜索结果数量必须在1到20之间"
            )

        # 6.4 构建查询参数
        params: dict[str, str | int | float] = {
            "location": query,
            "number": max_results,
            "lang": "zh",
        }

        # 限制国家或地区范围
        if country_code is not None:

            params["range"] = (
                country_code.lower()
            )

        # 限制上级行政区域
        if administrative_area is not None:

            params["adm"] = (
                self._validate_location_name(
                    administrative_area
                )
            )

        # 6.5 调用第三方 API
        try:

            payload = self._client.get(
                self.SEARCH_PATH,
                params=params,
            )

        except QWeatherAPIError as exc:

            # 204 表示没有相关数据
            if (
                exc.status_code == 204
                or exc.provider_code == 204
            ):

                return LocationSearchResult(

                    locations=[],

                    source=SourceInfo(
                        provider="qweather",
                        fetched_at=datetime.now(
                            timezone.utc
                        ),
                    ),
                )

            # 其他 API 异常继续向上传递
            raise

        # 记录本次实际获取时间
        fetched_at = datetime.now(
            timezone.utc
        )

        # 6.6 获取原始地区列表
        raw_locations = payload.get(
            "location"
        )

        if not isinstance(
            raw_locations,
            list,
        ):

            raise QWeatherResponseError(
                "地理位置搜索结果格式不合法"
            )

        # 6.7 转换标准地区数据
        locations: list[LocationInfo] = []

        # 用于避免重复地区
        seen_ids: set[str] = set()

        for raw_location in raw_locations:

            location = self._parse_location(
                raw_location,
                country_code,
            )

            # 相同 Location ID 不重复返回
            if location.location_id in seen_ids:
                continue

            seen_ids.add(
                location.location_id
            )

            locations.append(location)

            # 限制最终结果数量
            if len(locations) >= max_results:
                break

        # 6.8 解析数据来源
        source = self._parse_source(
            payload,
            fetched_at,
        )

        # 6.9 返回标准化搜索结果
        return LocationSearchResult(
            locations=locations,
            source=source,
        )