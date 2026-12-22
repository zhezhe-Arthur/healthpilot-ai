from datetime import datetime, timezone

from pydantic import ValidationError

from app.infrastructure.qweather_client import (
    QWeatherClient,
    QWeatherResponseError,
)

from app.schemas.environment import (
    LocationInfo,
    WeatherAlertInfo,
    WeatherAlertsInfo,
)

from app.tools.environment.normalization import (
    read_object,
    read_text,
    parse_metadata_source,
)


class WeatherAlertTool:
    """气象灾害预警查询工具。"""

    def __init__(
        self,
        client: QWeatherClient,
    ) -> None:
        self._client = client

    # 1. 查询指定区域的气象灾害预警
    def get_current_alerts(
        self,
        location: LocationInfo,
    ) -> WeatherAlertsInfo:

        latitude = f"{location.latitude:.2f}"
        longitude = f"{location.longitude:.2f}"

        path = (
            f"/weatheralert/v1/current/"
            f"{latitude}/{longitude}"
        )

        payload = self._client.get(
            path,
            params={
                "lang": "zh",
                "localTime": "true",
            },
        )

        fetched_at = datetime.now(timezone.utc)

        # 解析数据来源
        source = parse_metadata_source(
            payload,
            fetched_at,
        )

        # 解析预警列表
        alerts = self._parse_alerts(payload)

        return WeatherAlertsInfo(
            location_id=location.location_id,
            alerts=alerts,
            source=source,
        )

    # 2. 解析预警列表
    @classmethod
    def _parse_alerts(
        cls,
        payload: dict,
    ) -> list[WeatherAlertInfo]:

        metadata = read_object(
            payload.get("metadata")
        )

        zero_result = metadata.get("zeroResult")
        raw_alerts = payload.get("alerts")

        if type(zero_result) is not bool:
            raise QWeatherResponseError(
                "天气预警查询结果标识不合法"
            )

        # 请求成功，但没有预警数据
        if zero_result is True:

            if raw_alerts is None or raw_alerts == []:
                return []

            raise QWeatherResponseError(
                "天气预警响应状态与数据不一致"
            )

        # 存在预警时必须返回合法列表
        if (
            not isinstance(raw_alerts, list)
            or not raw_alerts
        ):
            raise QWeatherResponseError(
                "天气预警列表不合法"
            )

        alerts: list[WeatherAlertInfo] = []
        seen_ids: set[str] = set()

        for raw_alert in raw_alerts:

            alert = cls._parse_alert(
                read_object(raw_alert)
            )

            if alert.alert_id in seen_ids:
                raise QWeatherResponseError(
                    "存在重复的天气预警ID"
                )

            seen_ids.add(alert.alert_id)
            alerts.append(alert)

        return alerts

    # 3. 解析单条预警
    @classmethod
    def _parse_alert(
        cls,
        raw: dict,
    ) -> WeatherAlertInfo:

        event_type = read_object(
            raw.get("eventType")
        )

        message_type = read_object(
            raw.get("messageType")
        )

        color = read_object(
            raw.get("color")
        )

        try:
            return WeatherAlertInfo(
                alert_id=cls._required_text(
                    raw.get("id")
                ),

                headline=cls._required_text(
                    raw.get("headline")
                ),

                event_type=cls._required_text(
                    event_type.get("name")
                ),

                event_code=read_text(
                    event_type.get("code")
                ),

                sender=read_text(
                    raw.get("senderName")
                ),

                message_type=(
                    read_text(message_type.get("code"))
                    or "unknown"
                ),

                supersedes=cls._parse_supersedes(
                    message_type.get("supersedes")
                ),

                severity=(
                    read_text(raw.get("severity"))
                    or "unknown"
                ),

                urgency=(
                    read_text(raw.get("urgency"))
                    or "unknown"
                ),

                color=read_text(
                    color.get("code")
                ),

                issued_at=cls._parse_datetime(
                    raw.get("issuedTime")
                ),

                effective_at=cls._parse_datetime(
                    raw.get("effectiveTime")
                ),

                onset_at=cls._parse_datetime(
                    raw.get("onsetTime")
                ),

                expires_at=cls._parse_datetime(
                    raw.get("expireTime")
                ),

                description=read_text(
                    raw.get("description")
                ),

                instruction=read_text(
                    raw.get("instruction")
                ),
            )

        except ValidationError as exc:
            raise QWeatherResponseError(
                "天气预警数据校验失败"
            ) from exc

    # 4. 解析必要字符串
    @staticmethod
    def _required_text(
        value: object,
    ) -> str:

        result = read_text(value)

        if result is None:
            raise QWeatherResponseError(
                "天气预警缺少必要字段"
            )

        return result

    # 5. 解析被替换或取消的预警ID
    @classmethod
    def _parse_supersedes(
        cls,
        value: object,
    ) -> list[str]:

        if value is None:
            return []

        if not isinstance(value, list):
            raise QWeatherResponseError(
                "天气预警关联ID格式不合法"
            )

        return [
            cls._required_text(item)
            for item in value
        ]

    # 6. 解析带时区的时间
    @staticmethod
    def _parse_datetime(
        value: object,
    ) -> datetime | None:

        text = read_text(value)

        if text is None:
            return None

        try:
            result = datetime.fromisoformat(
                text.replace("Z", "+00:00")
            )

        except ValueError as exc:
            raise QWeatherResponseError(
                "天气预警时间格式不合法"
            ) from exc

        if (
            result.tzinfo is None
            or result.utcoffset() is None
        ):
            raise QWeatherResponseError(
                "天气预警时间缺少时区"
            )

        return result