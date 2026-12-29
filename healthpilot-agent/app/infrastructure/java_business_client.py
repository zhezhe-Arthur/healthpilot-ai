import json
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urlsplit

import httpx

from app.config import settings

from pydantic import TypeAdapter, ValidationError
from app.schemas.health_goal import HealthGoalResponse

from app.schemas.health_profile import (
    HealthProfileResponse,
)

from app.schemas.user_location import (
    UserLocationResponse,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
    ServiceAuthenticationError,
    parse_delegation_token,
)

from app.infrastructure.service_jwt_issuer import (
    issue_service_jwt,
    ServiceJwtIssuerConfigurationError,
)

import re

from typing import get_args

from app.schemas.user_memory import (
    MemoryCategory,
    MEMORY_KEY_PATTERN,
    InternalUserMemoryResponse,
    InternalUserMemoryPageResponse,
)

# 1. 统一业务客户端异常

class JavaBusinessClientError(RuntimeError):
    """Java业务客户端基础异常。"""
    pass


class JavaBusinessAuthenticationError(
    JavaBusinessClientError
):
    """跨服务认证失败。"""
    pass


class JavaBusinessAccessDeniedError(
    JavaBusinessClientError
):
    """业务访问权限不足。"""
    pass


class JavaBusinessUnavailableError(
    JavaBusinessClientError
):
    """Java业务服务不可用。"""
    pass


class JavaBusinessResponseError(
    JavaBusinessClientError
):
    """Java业务响应不符合约定。"""
    pass


class JavaBusinessNotFoundError(
    JavaBusinessClientError
):
    """业务资源不存在。"""
    pass


# 2. Java业务客户端
class _NoCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


class JavaBusinessClient:

    MAX_RESPONSE_BYTES = 64 * 1024
    HEALTH_GOALS_PATH = "/internal/api/v1/health-goals"
    _goals = TypeAdapter(list[HealthGoalResponse])

    HEALTH_PROFILE_PATH = (
        "/internal/api/v1/health-profile"
    )

    USER_LOCATION_PATH = (
        "/internal/api/v1/user-location"
    )

    USER_MEMORIES_PATH = (
        "/internal/api/v1/memories"
    )

    USER_MEMORY_BY_KEY_PATH = (
        "/internal/api/v1/memories/by-key"
    )

    def __init__(self) -> None:

        # 1. 校验Java服务地址
        base_url = settings.java_server_url

        parsed = urlsplit(base_url)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "?" in base_url or "#" in base_url or "\\" in base_url
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in base_url)
            or parsed.path not in ("", "/")
            or parsed.netloc.endswith(":") or parsed.port == 0
        ):
            raise ValueError(
                "Java业务服务地址格式不合法"
            )

        # 校验端口是否合法
        _ = parsed.port

        # 非本机服务必须使用HTTPS
        if (
            parsed.scheme == "http"
            and parsed.hostname not in (
                "127.0.0.1",
                "localhost",
                "::1",
            )
        ):
            raise ValueError(
                "非本机Java业务服务必须使用HTTPS"
            )

        # 2. 校验连接池配置
        if (
            settings.java_http_max_keepalive_connections
            > settings.java_http_max_connections
        ):
            raise ValueError(
                "HTTP空闲连接数量不能超过最大连接数量"
            )

        self._base_url = base_url.removesuffix("/")

        # 3. HTTP连接池
        limits = httpx.Limits(
            max_connections=(
                settings.java_http_max_connections
            ),
            max_keepalive_connections=(
                settings.java_http_max_keepalive_connections
            ),
            keepalive_expiry=(
                settings.java_http_keepalive_expiry
            ),
        )

        # 4. HTTP超时
        timeout = httpx.Timeout(
            connect=(
                settings.java_http_connect_timeout
            ),
            read=(
                settings.java_http_read_timeout
            ),
            write=(
                settings.java_http_write_timeout
            ),
            pool=(
                settings.java_http_pool_timeout
            ),
        )

        # 5. 创建HTTP客户端
        self._client = httpx.Client(
            cookies=CookieJar(policy=_NoCookies()),
            limits=limits,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        )


    # 3. 构造认证请求头
    def _build_auth_headers(
        self,
        context: AuthenticatedContext,
    ) -> dict[str, str]:

        # 1. 校验认证上下文类型
        if not isinstance(
            context,
            AuthenticatedContext,
        ):
            raise TypeError(
                "必须提供可信认证上下文"
            )

        # 2. 提取委托凭证
        try:

            delegation_token = parse_delegation_token(
                context.delegation_token
            )

        except ServiceAuthenticationError:

            raise JavaBusinessAuthenticationError(
                "用户委托凭证不合法"
            ) from None

        if delegation_token is None:

            raise JavaBusinessAuthenticationError(
                "当前请求缺少用户委托授权"
            )

        # 3. 签发Python服务JWT
        try:

            service_token = issue_service_jwt(
                delegation_token
            )

        except ServiceJwtIssuerConfigurationError:

            raise JavaBusinessUnavailableError(
                "服务JWT签发组件不可用"
            ) from None

        # 4. 返回本次请求的认证信息
        return {
            "Authorization": f"Bearer {service_token}",
            "X-User-Delegation": delegation_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }


    # 4. 统一响应处理
    def _parse_response(
        self,
        response: httpx.Response,
        expected_type: type = dict,
    ) -> dict | list:

        status = response.status_code

        # 1. 认证失败
        if status == 401:

            raise JavaBusinessAuthenticationError(
                "Java业务服务认证失败"
            )

        # 2. 权限不足
        if status == 403:

            raise JavaBusinessAccessDeniedError(
                "没有对应业务访问权限"
            )

        # 3. 资源不存在
        if status == 404:

            raise JavaBusinessNotFoundError(
                "Java业务资源不存在"
            )

        # 4. 服务不可用
        if status == 429 or status >= 500:

            raise JavaBusinessUnavailableError(
                "Java业务服务暂时不可用"
            )

        # 5. 非预期HTTP状态
        if status != 200:

            raise JavaBusinessResponseError(
                "Java业务服务返回非预期状态"
            )

        # 6. 校验响应类型
        content_type = (
            response.headers
            .get("Content-Type", "")
            .split(";", 1)[0]
            .strip()
            .lower()
        )

        if content_type != "application/json":

            raise JavaBusinessResponseError(
                "Java业务响应类型不合法"
            )

        # 7. 解析JSON
        try:

            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise JavaBusinessResponseError("Java业务响应编码不合法")
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > self.MAX_RESPONSE_BYTES:
                    raise JavaBusinessResponseError("Java业务响应过大")
                body.extend(chunk)
            payload = json.loads(body)

        except (ValueError, UnicodeError, RecursionError):

            raise JavaBusinessResponseError(
                "Java业务响应不是合法JSON"
            ) from None

        # 8. 校验响应结构
        if not isinstance(payload, dict):

            raise JavaBusinessResponseError(
                "Java业务响应结构不合法"
            )

        # 9. 校验业务状态码
        code = payload.get("code")

        if type(code) is not int or code != 0:

            raise JavaBusinessResponseError(
                "Java业务处理未成功"
            )

        # 10. 校验业务数据
        data = payload.get("data")

        if not isinstance(data, expected_type):

            raise JavaBusinessResponseError(
                "Java业务数据结构不合法"
            )

        return data


    # 5. 内部GET请求
    def _get(
            self,
            path: str,
            context: AuthenticatedContext,
            *,
            params: dict[str, str | int] | None = None,
    ) -> dict | list:

        # 1. 接口白名单
        if path not in (
                self.HEALTH_PROFILE_PATH,
                self.HEALTH_GOALS_PATH,
                self.USER_LOCATION_PATH,
                self.USER_MEMORIES_PATH,
                self.USER_MEMORY_BY_KEY_PATH,
        ):
            raise ValueError(
                "不允许访问该Java业务接口"
            )

        # 2. 构造本次请求认证信息
        headers = self._build_auth_headers(
            context
        )

        # 3. 创建HTTP请求
        request = httpx.Request(
            method="GET",
            url=self._base_url + path,
            headers=headers,
            params=params,
        )

        # 4. 执行请求
        try:

            response = self._client.send(
                request,
                stream=True,
            )

            try:

                return self._parse_response(
                    response,
                    list
                    if path == self.HEALTH_GOALS_PATH
                    else dict,
                )

            finally:
                response.close()

        except httpx.RequestError:

            raise JavaBusinessUnavailableError(
                "Java业务服务网络通信失败"
            ) from None

    # 6. 查询当前用户健康画像
    def get_health_profile(
            self,
            context: AuthenticatedContext,
    ) -> HealthProfileResponse:

        # 1. 获取Java业务数据
        data = self._get(
            path=self.HEALTH_PROFILE_PATH,
            context=context,
        )

        # 2. 验证健康画像数据结构
        try:

            return HealthProfileResponse.model_validate(
                data
            )

        except ValidationError:

            raise JavaBusinessResponseError(
                "Java健康画像数据结构不合法"
            ) from None


    # 7. 获取进行中的健康目标
    def get_health_goals(self, context: AuthenticatedContext) -> list[HealthGoalResponse]:
        data = self._get(path=self.HEALTH_GOALS_PATH, context=context)
        try:
            return self._goals.validate_python(data)
        except ValidationError:
            raise JavaBusinessResponseError("Java健康目标数据结构不合法") from None

    # 8. 查询当前用户所在地
    def get_user_location(
            self,
            context: AuthenticatedContext,
    ) -> UserLocationResponse:

        # 1. 获取Java业务数据
        data = self._get(
            path=self.USER_LOCATION_PATH,
            context=context,
        )

        # 2. 校验所在地响应结构
        try:

            return UserLocationResponse.model_validate(
                data
            )

        except ValidationError:

            raise JavaBusinessResponseError(
                "Java所在地数据结构不合法"
            ) from None

    def get_user_memories(
            self,
            context: AuthenticatedContext,
            *,
            category: MemoryCategory | None = None,
            page: int = 0,
            size: int = 8,
    ) -> InternalUserMemoryPageResponse:

        # 1. 校验查询参数
        if category is not None:
            if category not in get_args(MemoryCategory):
                raise ValueError("记忆分类不合法")

        if type(page) is not int or not 0 <= page <= 1000:
            raise ValueError("记忆分页页码不合法")

        if type(size) is not int or not 1 <= size <= 8:
            raise ValueError("记忆分页大小不合法")

        # 2. 构造请求参数
        params = {
            "page": page,
            "size": size,
        }

        if category is not None:
            params["category"] = category

        # 3. 调用Java
        data = self._get(
            path=self.USER_MEMORIES_PATH,
            context=context,
            params=params,
        )

        # 4. 验证返回结构
        try:

            result = (
                InternalUserMemoryPageResponse
                .model_validate(data)
            )

        except ValidationError:

            raise JavaBusinessResponseError(
                "Java长期记忆响应结构不合法"
            ) from None

        # 5. 校验返回数据与请求一致
        if result.page != page or result.size != size:
            raise JavaBusinessResponseError(
                "Java长期记忆分页响应不一致"
            )

        if category is not None:

            if any(
                    item.category != category
                    for item in result.memories
            ):
                raise JavaBusinessResponseError(
                    "Java长期记忆分类响应不一致"
                )

        return result

    # 9. 释放HTTP连接资源
    def close(self) -> None:

        self._client.close()

    def get_user_memory_by_key(
            self,
            context: AuthenticatedContext,
            memory_key: str,
    ) -> InternalUserMemoryResponse | None:

        # 1. 校验记忆编码
        if (
                not isinstance(memory_key, str)
                or len(memory_key) > 128
                or not re.fullmatch(
            MEMORY_KEY_PATTERN,
            memory_key,
        )
        ):
            raise ValueError("记忆编码不合法")

        # 2. 调用Java
        try:

            data = self._get(
                path=self.USER_MEMORY_BY_KEY_PATH,
                context=context,
                params={
                    "memoryKey": memory_key,
                },
            )

        except JavaBusinessNotFoundError:
            return None

        # 3. 验证返回结构
        try:

            result = (
                InternalUserMemoryResponse
                .model_validate(data)
            )

        except ValidationError:

            raise JavaBusinessResponseError(
                "Java长期记忆响应结构不合法"
            ) from None

        # 4. 防止返回与请求不一致的数据
        if result.memory_key != memory_key:
            raise JavaBusinessResponseError(
                "Java长期记忆编码响应不一致"
            )

        return result