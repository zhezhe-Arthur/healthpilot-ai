
import logging

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import jwt

from cryptography.hazmat.primitives import (
    serialization,
)

from cryptography.hazmat.primitives.asymmetric.rsa import (
    RSAPublicKey,
)

from cryptography.exceptions import UnsupportedAlgorithm

from app.config import settings


logger = logging.getLogger(__name__)


# 1. 统一认证异常
class ServiceAuthenticationError(RuntimeError):
    """服务JWT认证失败。"""
    pass


class ServiceAuthConfigurationError(RuntimeError):
    """服务认证配置或密钥加载异常。"""
    pass


# 2. 可信身份上下文
@dataclass(frozen=True)
class AuthenticatedContext:

    # JWT 签发服务
    service_name: str

    # 经过验证的用户ID
    user_id: int

    # JWT 唯一标识
    jti: str

    # JWT 签发时间
    issued_at: int

    # JWT 过期时间
    expires_at: int


# 3. 加载RSA公钥
@lru_cache(maxsize=1)
def load_public_key() -> RSAPublicKey:
    """
    加载并缓存RSA公钥。

    避免每次验证JWT时，
    都重新读取文件和解析公钥。
    """

    try:
        public_key_path = Path(
            settings.service_jwt_public_key_path
        )
        # 读取 PEM 公钥文件
        public_key_bytes = (
            public_key_path.read_bytes()
        )
        # 恢复公钥对象
        public_key = (
            serialization.load_pem_public_key(
                public_key_bytes
            )
        )
        # 只允许 RSA 公钥
        if not isinstance(
            public_key,
            RSAPublicKey,
        ):
            raise ValueError(
                "服务JWT必须使用RSA公钥"
            )
        # RSA 最小密钥长度
        if public_key.key_size < 2048:

            raise ValueError(
                "RSA公钥长度不能低于2048位"
            )

        return public_key

    except (
        OSError,
        ValueError,
        TypeError,
        UnsupportedAlgorithm,
    ) as exc:
        logger.error(
            "服务JWT公钥加载失败：%s",
            type(exc).__name__,
        )

        raise ServiceAuthConfigurationError(
            "服务认证公钥加载失败"
        ) from exc


# 4. 用户身份解析
def parse_user_id(raw_user_id: object) -> int:
    """
    将JWT中的sub转换为Java Long范围的用户ID。
    """

    if not isinstance(raw_user_id, str):
        raise ServiceAuthenticationError(
            "用户身份不合法"
        )
    if (
        not raw_user_id
        or not raw_user_id.isascii()
        or not raw_user_id.isdecimal()
        or len(raw_user_id) > 19
    ):

        raise ServiceAuthenticationError(
            "用户身份不合法"
        )

    user_id = int(raw_user_id)

    # Java Long 的最大值
    if not 0 < user_id <= 9223372036854775807:

        raise ServiceAuthenticationError(
            "用户身份不合法"
        )

    return user_id


# 5. JWT唯一标识校验
def validate_jti(raw_jti: object) -> str:
    """
    验证Java签发的JWT唯一标识。

    要求采用标准UUID字符串格式。
    """

    if (
        not isinstance(raw_jti, str)
        or len(raw_jti) != 36
    ):
        raise ServiceAuthenticationError(
            "JWT唯一标识不合法"
        )
    try:
        parsed = UUID(raw_jti)
    except ValueError as exc:
        raise ServiceAuthenticationError(
            "JWT唯一标识不合法"
        ) from exc

    # 要求采用统一的小写UUID格式
    if str(parsed) != raw_jti:

        raise ServiceAuthenticationError(
            "JWT唯一标识格式不合法"
        )
    return raw_jti


# 6. JWT签名与声明验证
def authenticate_service_jwt(
    token: str,
) -> AuthenticatedContext:
    """
    验证Java签发的RS256 Service JWT。

    验证成功后返回可信用户上下文。

    本函数暂时不负责：
        Redis防重放
        用户请求限流
        会话归属校验
    """

    # 6.1 基础参数校验
    if not isinstance(token, str) or not token:

        raise ServiceAuthenticationError(
            "服务JWT不能为空"
        )

    # 防止异常超长令牌消耗过多资源
    if len(token) > 8192:

        raise ServiceAuthenticationError(
            "服务JWT长度不合法"
        )

    # 6.2 获取RSA公钥
    public_key = load_public_key()

    # 6.3 验证签名和基础声明
    try:
        payload = jwt.decode(
            token,
            # RSA公钥对象
            public_key,
            # 禁止其他JWT签名算法
            algorithms=["RS256"],
            # 校验签发方
            issuer=settings.service_jwt_issuer,
            # 校验接收方
            audience=settings.service_jwt_audience,
            # 允许轻微服务器时间偏差
            leeway=settings.service_jwt_leeway,
            # 必须包含的JWT字段
            options={
                "require": [
                    "iss",
                    "aud",
                    "sub",
                    "token_type",
                    "iat",
                    "exp",
                    "jti",
                ],
            },
        )

    except (
        jwt.InvalidTokenError,
        TypeError,
        ValueError,
        OverflowError,
    ) as exc:
        # 只记录异常类型，不记录完整JWT
        logger.warning(
            "服务JWT验证失败：%s",
            type(exc).__name__,
        )

        raise ServiceAuthenticationError(
            "服务JWT验证失败"
        ) from exc

    # 6.4 验证令牌类型
    if payload["token_type"] != "service":

        raise ServiceAuthenticationError(
            "令牌类型不合法"
        )

    # 6.5 验证时间字段
    issued_at = payload["iat"]
    expires_at = payload["exp"]

    if (
        type(issued_at) is not int
        or type(expires_at) is not int
    ):

        raise ServiceAuthenticationError(
            "JWT时间字段不合法"
        )

    # 校验签发时间与过期时间之间的差值
    duration = expires_at - issued_at

    if not 0 < duration <= settings.service_jwt_max_ttl:

        raise ServiceAuthenticationError(
            "服务JWT有效期不合法"
        )

    # 6.6 提取可信用户身份
    user_id = parse_user_id(
        payload["sub"]
    )
    # 6.7 验证JWT唯一标识
    jti = validate_jti(
        payload["jti"]
    )

    # 6.8 生成不可变认证上下文
    return AuthenticatedContext(
        service_name=payload["iss"],
        user_id=user_id,
        jti=jti,
        issued_at=issued_at,
        expires_at=expires_at,
    )
