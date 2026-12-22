import time

from pathlib import Path
from threading import Lock

import jwt

from cryptography.exceptions import UnsupportedAlgorithm

from cryptography.hazmat.primitives import (
    serialization,
)

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from app.config import Settings, settings


# 1. 统一异常定义
class QWeatherError(RuntimeError):
    """和风天气服务基础异常。"""


class QWeatherConfigurationError(QWeatherError):
    """和风天气配置异常。"""


class QWeatherAuthenticationError(QWeatherError):
    """和风天气 JWT 签发异常。"""

# 2. 和风天气 JWT 服务
class QWeatherJwtService:
    """
    负责和风天气 JWT 认证。

    主要职责：
        1. 加载 Ed25519 私钥。
        2. 签发 JWT。
        3. 缓存 JWT。
        4. 管理 Token 有效期。
        5. 保证多线程访问安全。
    """

    def __init__(
        self,
        config: Settings | None = None,
    ):

        self._config = (
            config if config is not None
            else settings
        )

        # Ed25519 私钥缓存
        self._private_key: Ed25519PrivateKey | None = None

        # JWT 字符串缓存
        self._token: str | None = None

        # Token 过期时间
        self._expires_at: int = 0

        # Token 签发时间
        self._issued_at: int = 0

        # 多线程互斥锁
        self._lock = Lock()

    # 3. 配置检查
    def _validate_configuration(self) -> None:

        if not self._config.qweather_enabled:
            raise QWeatherConfigurationError(
                "和风天气服务未启用"
            )

        required_fields = (
            self._config.qweather_developer_id,
            self._config.qweather_project_id,
            self._config.qweather_credential_id,
            self._config.qweather_private_key_path,
        )

        if any(
            not value.strip()
            for value in required_fields
        ):
            raise QWeatherConfigurationError(
                "和风天气认证配置不完整"
            )


    # 4. 加载 Ed25519 私钥
    def _load_private_key(
        self,
    ) -> Ed25519PrivateKey:

        # 已经加载过，直接复用
        if self._private_key is not None:
            return self._private_key

        try:

            private_key_path = Path(
                self._config.qweather_private_key_path
            )

            private_key_bytes = (
                private_key_path.read_bytes()
            )

            private_key = (
                serialization.load_pem_private_key(
                    private_key_bytes,
                    password=None,
                )
            )

        except (
            OSError,
            ValueError,
            TypeError,
            UnsupportedAlgorithm,
        ):

            raise QWeatherConfigurationError(
                "和风天气私钥加载失败"
            ) from None

        # 禁止使用其他类型的私钥
        if not isinstance(
            private_key,
            Ed25519PrivateKey,
        ):

            raise QWeatherConfigurationError(
                "和风天气必须使用 Ed25519 私钥"
            )

        # 缓存私钥对象
        self._private_key = private_key

        return private_key

    # 5. 生成 JWT
    def _generate_token(self) -> str:

        private_key = self._load_private_key()

        # 当前 Unix 时间戳
        now = int(time.time())

        # 向前偏移 30 秒，容忍轻微时间误差
        issued_at = now - 30

        # 计算 JWT 过期时间
        expires_at = (
            now + self._config.qweather_jwt_ttl
        )

        # JWT Header
        headers = {
            "kid": (
                self._config.qweather_credential_id
            ),
        }

        # JWT Payload
        payload = {
            "iss": (
                self._config.qweather_developer_id
            ),
            "sub": (
                self._config.qweather_project_id
            ),
            "iat": issued_at,
            "exp": expires_at,
        }

        try:

            token = jwt.encode(
                payload,
                private_key,
                algorithm="EdDSA",
                headers=headers,
            )

        except (
            jwt.PyJWTError,
            ValueError,
            TypeError,
        ):

            raise QWeatherAuthenticationError(
                "和风天气 JWT 签发失败"
            ) from None

        # 更新缓存
        self._token = token

        self._issued_at = issued_at

        self._expires_at = expires_at

        return token

    # 6. 获取可用 JWT
    def get_token(self) -> str:

        self._validate_configuration()

        # 保证检查和刷新过程不会并发执行
        with self._lock:

            now = int(time.time())

            # 提前 30 秒刷新
            refresh_margin = 30

            if (
                self._token is not None
                and self._issued_at <= now
                and now < (
                    self._expires_at
                    - refresh_margin
                )
            ):

                return self._token

            # 不存在或即将过期
            return self._generate_token()

    # 7. 主动清除 Token 缓存
    def clear_token(self) -> None:

        with self._lock:

            self._token = None

            self._issued_at = 0

            self._expires_at = 0