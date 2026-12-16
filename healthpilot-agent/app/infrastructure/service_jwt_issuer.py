import logging
import hashlib
import jwt

from datetime import datetime, timezone
from uuid import uuid4
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.exceptions import UnsupportedAlgorithm

from app.config import settings
from app.infrastructure.service_auth import parse_delegation_token, ServiceAuthenticationError


logger = logging.getLogger(__name__)


# 1. 服务 JWT 签发配置异常
class ServiceJwtIssuerConfigurationError(RuntimeError):
    """服务 JWT 签发配置或私钥加载异常。"""

    pass


# 2. 加载并缓存 RSA 私钥
@lru_cache(maxsize=1)
def load_private_key() -> RSAPrivateKey:
    """
    加载 Python 服务的 RSA 私钥。

    私钥加载成功后缓存到进程内存，
    避免每次签发 JWT 时重复读取磁盘。
    """

    try:

        # 2.1 获取私钥文件路径
        private_key_path = Path(
            settings.outbound_service_jwt_private_key_path
        )

        # 2.2 读取 PEM 私钥文件
        private_key_bytes = private_key_path.read_bytes()

        # 2.3 将 PEM 数据反序列化为私钥对象
        private_key = serialization.load_pem_private_key(
            private_key_bytes,
            password=None,
        )

        # 2.4 校验私钥类型
        if not isinstance(
            private_key,
            RSAPrivateKey,
        ):
            raise ValueError(
                "服务 JWT 必须使用 RSA 私钥"
            )

        # 2.5 校验 RSA 密钥长度
        if private_key.key_size < 2048:
            raise ValueError(
                "RSA 私钥长度不能低于 2048 位"
            )

        return private_key

    except (
        OSError,
        ValueError,
        TypeError,
        UnsupportedAlgorithm,
    ) as exc:

        logger.error(
            "Python 服务 JWT 私钥加载失败：%s",
            type(exc).__name__,
        )

        raise ServiceJwtIssuerConfigurationError(
            "Python 服务 JWT 私钥加载失败"
        ) from exc

# 3. 签发 Python 出站服务 JWT
def issue_service_jwt(
    delegation_token: str,
) -> str:
    """
    签发 Python 调用 Java 内部业务接口的服务 JWT。

    delegation_token 为 Java 签发的用户委托凭证，
    服务 JWT 通过 SHA256 摘要与该凭证绑定。
    """

    # 3.1 校验委托凭证的基本格式
    try:
        if parse_delegation_token(delegation_token) is None:
            raise ValueError("用户委托凭证不能为空")
    except ServiceAuthenticationError:
        raise ValueError(
            "用户委托凭证格式不合法"
        ) from None

    # 3.2 加载 RSA 私钥
    private_key = load_private_key()

    # 3.3 获取当前 UTC 时间戳
    now = int(
        datetime.now(timezone.utc).timestamp()
    )

    # 3.4 计算委托凭证的 SHA256 摘要
    delegation_sha256 = hashlib.sha256(
        delegation_token.encode("ascii")
    ).hexdigest()

    # 3.5 构造 JWT Payload
    payload = {

        # 签发方
        "iss": settings.outbound_service_jwt_issuer,

        # 接收方
        "aud": settings.outbound_service_jwt_audience,

        # 服务主体
        "sub": "healthpilot-agent",

        # 令牌类型
        "token_type": "service",

        # 签发时间
        "iat": now,

        # 过期时间
        "exp": (
            now
            + settings.outbound_service_jwt_expiration_seconds
        ),

        # JWT 唯一标识
        "jti": str(uuid4()),

        # 用户委托凭证摘要
        "delegation_sha256": delegation_sha256,
    }

    # 3.6 使用 RSA 私钥签名
    try:
        return jwt.encode(payload, private_key, algorithm="RS256", headers={"typ": "JWT"})
    except (jwt.PyJWTError, ValueError, TypeError, UnsupportedAlgorithm):
        raise ServiceJwtIssuerConfigurationError("Python 服务 JWT 签发失败") from None
