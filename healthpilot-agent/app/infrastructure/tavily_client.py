import httpx

from app.config import settings


# 1. Tavily 统一异常定义
class TavilyError(RuntimeError):
    """Tavily 基础异常。"""


class TavilyConfigurationError(TavilyError):
    """Tavily 配置异常。"""


class TavilyRequestError(TavilyError):
    """Tavily 网络请求异常。"""


class TavilyResponseError(TavilyError):
    """Tavily 响应数据异常。"""


class TavilyAPIError(TavilyError):
    """Tavily API 状态异常。"""

    def __init__(self, status_code: int) -> None:

        self.status_code = status_code

        super().__init__(
            f"Tavily API 请求失败：HTTP {status_code}"
        )


# 2. Tavily HTTP Client
class TavilyClient:

    API_URL = "https://api.tavily.com/search"

    def __init__(
        self,
        config=None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:

        config = settings if config is None else config

        # 检查服务是否启用
        if not config.tavily_enabled:
            raise TavilyConfigurationError(
                "Tavily 搜索服务未启用"
            )

        # 读取 API Key
        if config.tavily_api_key is None:
            raise TavilyConfigurationError(
                "未配置 Tavily API Key"
            )

        api_key = (
            config.tavily_api_key
            .get_secret_value()
            .strip()
        )

        if not api_key:
            raise TavilyConfigurationError(
                "Tavily API Key 不能为空"
            )

        # 创建 HTTP Client 及连接池
        self._client = httpx.Client(

            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },

            timeout=httpx.Timeout(
                config.environment_http_read_timeout,
                connect=config.environment_http_connect_timeout,
            ),

            limits=httpx.Limits(
                max_connections=(
                    config.environment_http_max_connections
                ),
                max_keepalive_connections=(
                    config.environment_http_max_connections
                ),
            ),

            follow_redirects=False,

            transport=transport,
        )

    # 3. 执行搜索请求
    def search(
        self,
        payload: dict,
    ) -> dict:

        try:
            response = self._client.post(
                self.API_URL,
                json=payload,
            )

        except httpx.TimeoutException:
            raise TavilyRequestError(
                "Tavily 搜索请求超时"
            ) from None

        except httpx.RequestError:
            raise TavilyRequestError(
                "Tavily 网络请求失败"
            ) from None

        # 检查 HTTP 状态
        if response.status_code != 200:

            raise TavilyAPIError(
                response.status_code
            )

        # 解析 JSON
        try:
            result = response.json()

        except ValueError:
            raise TavilyResponseError(
                "Tavily 返回了非法 JSON"
            ) from None

        if not isinstance(result, dict):

            raise TavilyResponseError(
                "Tavily 响应格式不合法"
            )

        return result

    # 4. 释放 HTTP 资源
    def close(self) -> None:

        self._client.close()

    # 5. 上下文管理器
    def __enter__(self) -> "TavilyClient":

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ) -> None:

        self.close()