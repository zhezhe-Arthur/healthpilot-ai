import math

from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.infrastructure.qweather_client import (
    QWeatherResponseError,
)

from app.schemas.environment import SourceInfo


# 1. 读取 JSON 对象
def read_object(
    value: object,
) -> dict[str, Any]:

    # 允许字段暂时缺失
    if value is None:
        return {}

    if not isinstance(value, dict):

        raise QWeatherResponseError(
            "环境数据对象格式不合法"
        )

    return value


# 2. 读取数值
def read_number(
    value: object,
) -> float | None:

    if value is None:
        return None

    # 拒绝布尔值及其他非数值类型
    if type(value) not in (int, float):

        raise QWeatherResponseError(
            "环境数据数值格式不合法"
        )

    try:

        number = float(value)

    except (ValueError, OverflowError):

        raise QWeatherResponseError(
            "环境数据数值转换失败"
        ) from None

    # 禁止 NaN、Infinity 等异常数值
    if not math.isfinite(number):

        raise QWeatherResponseError(
            "环境数据包含非有限数值"
        )

    return number


# 3. 读取文本
def read_text(
    value: object,
) -> str | None:

    if value is None:
        return None

    if not isinstance(value, str):

        raise QWeatherResponseError(
            "环境数据文本格式不合法"
        )

    result = value.strip()

    return result or None


# 4. 读取并校验带单位的数值
def read_measurement(
    raw: object,
    *,
    expected_unit: str,
    factor: float = 1.0,
) -> float | None:

    if raw is None:
        return None

    measurement = read_object(raw)

    value = read_number(
        measurement.get("value")
    )

    if value is None:
        return None

    unit = measurement.get("unit")

    # 校验第三方数据单位
    if unit != expected_unit:

        raise QWeatherResponseError(
            "环境数据单位不符合预期"
        )

    result = value * factor

    if not math.isfinite(result):

        raise QWeatherResponseError(
            "环境数据单位转换失败"
        )

    return round(result, 3)


# 5. 比例转换为百分比
def read_percent(
    raw: object,
) -> float | None:

    value = read_number(raw)

    if value is None:
        return None

    # 新版和风天气百分比数据使用0到1
    if not 0 <= value <= 1:

        raise QWeatherResponseError(
            "环境数据比例超出合法范围"
        )

    return round(
        value * 100,
        2,
    )


# 6. 解析新版 API 数据来源
def parse_metadata_source(
    payload: dict[str, Any],
    fetched_at: datetime,
) -> SourceInfo:

    metadata = read_object(
        payload.get("metadata")
    )

    attributions = metadata.get(
        "attributions"
    )

    attributions = metadata.get("attributions")

    # 查询成功但没有数据时，允许缺少归因字段
    if (
            "attributions" not in metadata
            and metadata.get("zeroResult") is True
    ):
        attributions = []

    if not isinstance(attributions, list):
        raise QWeatherResponseError(
            "数据归因信息格式不合法"
        )

    try:

        return SourceInfo(

            provider="qweather",

            fetched_at=fetched_at,

            attributions=attributions,
        )

    except ValidationError:

        raise QWeatherResponseError(
            "环境数据来源格式不合法"
        ) from None