import re

from typing import Any

import httpx

from app.config import Settings, settings

from app.infrastructure.qweather_auth import (
    QWeatherError,
    QWeatherConfigurationError,
    QWeatherJwtService,
)


# 1. HTTP 请求异常
class QWeatherRequestError(QWeatherError):
    """第三方网络通信请求失败。"""


class QWeatherResponseError(QWeatherError):
    """第三方响应格式不合法。"""


class QWeatherAPIError(QWeatherError):
    """第三方 API 返回业务异常。"""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        provider_code: int | None = None,
    ):

        super().__init__(message)

        self.status_code = status_code

        self.provider_code = provider_code


# 2. 和风天气 HTTP Client
class QWeatherClient:
    """
    负责与和风天气 API 进行 HTTP 通信。

    不负责：
        1. 数据业务转换。
        2. 健康计划生成。
        3. Redis 数据缓存。
        4. 用户权限判断。
    """

    def __init__(
        self,
        config: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ):

        self._config = (
            config if config is not None
            else settings
        )

        # 校验 API Host
        self._base_url = (
            self._build_base_url()
        )

        # JWT 认证服务
        self._auth_service = (
            QWeatherJwtService(
                config=self._config,
            )
        )

        # HTTP 超时配置
        timeout = httpx.Timeout(

            connect=(
                self._config
                .environment_http_connect_timeout
            ),

            read=(
                self._config
                .environment_http_read_timeout
            ),

            write=3.0,

            pool=2.0,
        )

        # HTTP 连接池配置
        limits = httpx.Limits(

            max_connections=(
                self._config
                .environment_http_max_connections
            ),

            max_keepalive_connections=min(
                5,
                self._config
                .environment_http_max_connections,
            ),

            keepalive_expiry=30.0,
        )

        # 创建 HTTP 客户端
        self._client = httpx.Client(

            base_url=self._base_url,

            timeout=timeout,

            limits=limits,

            # 禁止自动跟随重定向
            follow_redirects=False,

            # 保持 HTTPS 证书校验
            verify=True,

            headers={
                "Accept": "application/json",
            },

            # 方便后续 MockTransport 单元测试
            transport=transport,
        )

    # 3. 构建并校验 API 地址
    def _build_base_url(self) -> str:

        if not self._config.qweather_enabled:
            raise QWeatherConfigurationError(
                "和风天气服务未启用"
            )

        host = (
            self._config
            .qweather_api_host
            .strip()
            .lower()
        )

        # 只允许官方专属 API Host
        pattern = (
            r"(?:[a-z0-9]"
            r"(?:[a-z0-9-]{0,61}[a-z0-9])?"
            r"\.)+qweatherapi\.com"
        )

        if (
            len(host) > 253
            or re.fullmatch(pattern, host) is None
        ):

            raise QWeatherConfigurationError(
                "和风天气 API Host 格式不合法"
            )

        return f"https://{host}"

    # 4. 校验请求路径
    @staticmethod
    def _validate_path(path: str) -> None:
        """
        只接受由内部工具构建的 API 路径。

        禁止完整 URL、外部域名、
        查询字符串和路径跳转。
        """

        if re.fullmatch(
            r"/[A-Za-z0-9._/-]+",
            path,
        ) is None:

            raise QWeatherConfigurationError(
                "和风天气请求路径不合法"
            )

        if "//" in path or any(
            segment in {".", ".."}
            for segment in path.split("/")
        ):

            raise QWeatherConfigurationError(
                "和风天气请求路径不合法"
            )

    # 5. 处理 HTTP 状态码
    @staticmethod
    def _validate_http_status(
        response: httpx.Response,
    ) -> None:

        status_code = response.status_code

        if status_code == 200:
            return

        error_messages = {
            204: "和风天气暂无相关数据",
            400: "和风天气请求参数错误",
            401: "和风天气身份认证失败",
            402: "和风天气服务额度不足",
            403: "和风天气请求被拒绝",
            404: "和风天气资源不存在",
            429: "和风天气请求超过限制",
        }

        message = error_messages.get(
            status_code,
            "和风天气服务请求失败",
        )

        raise QWeatherAPIError(
            message,
            status_code=status_code,
        )

    # 6. JSON 响应解析
    @staticmethod
    def _parse_response(
        response: httpx.Response,
    ) -> dict[str, Any]:

        try:

            payload = response.json()

        except ValueError:

            raise QWeatherResponseError(
                "和风天气响应不是有效 JSON"
            ) from None

        if not isinstance(payload, dict):

            raise QWeatherResponseError(
                "和风天气响应必须为 JSON 对象"
            )

        # 错误响应结构保护
        if "error" in payload:

            raise QWeatherResponseError(
                "和风天气返回异常响应结构"
            )

        # 兼容带有 code 字段的旧版 API
        if "code" in payload:

            raw_code = payload["code"]

            if (
                type(raw_code) not in (str, int)
                or re.fullmatch(
                    r"[0-9]{3}",
                    str(raw_code),
                ) is None
            ):

                raise QWeatherResponseError(
                    "和风天气业务状态码不合法"
                )

            provider_code = int(raw_code)

            if provider_code != 200:

                raise QWeatherAPIError(
                    "和风天气业务请求失败",
                    status_code=response.status_code,
                    provider_code=provider_code,
                )

        # 新版 API 可能没有 code 字段
        return payload

    # 7. 统一 GET 请求
    def get(
        self,
        path: str,
        params: dict[
            str,
            str | int | float,
        ] | None = None,
    ) -> dict[str, Any]:
        """
        向和风天气发起只读 GET 请求。
        """

        self._validate_path(path)

        # 获取有效 JWT
        token = self._auth_service.get_token()

        try:

            response = self._client.get(

                path,

                params=params,

                headers={
                    "Authorization": (
                        f"Bearer {token}"
                    ),
                },
            )

        except httpx.TimeoutException:

            raise QWeatherRequestError(
                "和风天气请求超时"
            ) from None

        except httpx.RequestError:

            raise QWeatherRequestError(
                "和风天气网络请求失败"
            ) from None

        # 401 可能意味着当前 Token 已不可用
        if response.status_code == 401:

            self._auth_service.clear_token()

        # 校验 HTTP 状态
        self._validate_http_status(response)

        # 解析 JSON 响应
        return self._parse_response(response)

    # 8. 释放 HTTP 连接资源
    def close(self) -> None:

        self._client.close()

    # 9. 上下文管理器
    def __enter__(self):

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.close()