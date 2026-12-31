import logging
import re

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import jwt

from cryptography.hazmat.primitives import serialization

from cryptography.hazmat.primitives.asymmetric.rsa import (
    RSAPublicKey,
)

from cryptography.exceptions import UnsupportedAlgorithm

from app.config import settings


logger = logging.getLogger(__name__)


# ==========================================
# 1. 统一认证异常
# ==========================================

class ServiceAuthenticationError(RuntimeError):
    """服务JWT认证失败。"""
    pass


class ServiceAuthConfigurationError(RuntimeError):
    """服务认证配置或密钥加载异常。"""
    pass


# ==========================================
# 2. 可信身份上下文
# ==========================================

@dataclass(frozen=True)
class AuthenticatedContext:

    # JWT签发服务
    service_name: str

    # 经过验证的用户ID
    user_id: int

    # JWT唯一标识
    jti: str

    # JWT签发时间
    issued_at: int

    # JWT过期时间
    expires_at: int

    # Java签发的用户委托凭证
    delegation_token: str | None = field(
        default=None,
        repr=False,
    )
    purpose: str | None = None


# ==========================================
# 3. 加载RSA公钥
# ==========================================

@lru_cache(maxsize=1)
def load_public_key() -> RSAPublicKey:
    """
    加载并缓存Java服务RSA公钥。

    避免每次验证JWT时，
    都重新读取文件和解析公钥。
    """

    try:

        # 1. 获取公钥文件路径
        public_key_path = Path(
            settings.service_jwt_public_key_path
        )

        # 2. 读取PEM公钥文件
        public_key_bytes = (
            public_key_path.read_bytes()
        )

        # 3. 恢复公钥对象
        public_key = (
            serialization.load_pem_public_key(
                public_key_bytes
            )
        )

        # 4. 只允许RSA公钥
        if not isinstance(
            public_key,
            RSAPublicKey,
        ):

            raise ValueError(
                "服务JWT必须使用RSA公钥"
            )

        # 5. 检查RSA最小密钥长度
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


# ==========================================
# 4. 用户身份解析
# ==========================================

def parse_user_id(
    raw_user_id: object,
) -> int:
    """
    将JWT中的sub转换为Java Long范围的用户ID。
    """

    # 1. 校验数据类型
    if not isinstance(raw_user_id, str):

        raise ServiceAuthenticationError(
            "用户身份不合法"
        )

    # 2. 校验字符串格式
    if (
        not raw_user_id
        or not raw_user_id.isascii()
        or not raw_user_id.isdecimal()
        or len(raw_user_id) > 19
    ):

        raise ServiceAuthenticationError(
            "用户身份不合法"
        )

    # 3. 转换为整数
    user_id = int(raw_user_id)

    # 4. 校验Java Long取值范围
    if not 0 < user_id <= 9223372036854775807:

        raise ServiceAuthenticationError(
            "用户身份不合法"
        )

    return user_id


# ==========================================
# 5. JWT唯一标识校验
# ==========================================

def validate_jti(
    raw_jti: object,
) -> str:
    """
    验证Java签发的JWT唯一标识。

    要求采用标准UUID字符串格式。
    """

    # 1. 基础格式校验
    if (
        not isinstance(raw_jti, str)
        or len(raw_jti) != 36
    ):

        raise ServiceAuthenticationError(
            "JWT唯一标识不合法"
        )

    # 2. 解析UUID
    try:

        parsed = UUID(raw_jti)

    except ValueError as exc:

        raise ServiceAuthenticationError(
            "JWT唯一标识不合法"
        ) from exc

    # 3. 要求采用标准小写UUID格式
    if str(parsed) != raw_jti:

        raise ServiceAuthenticationError(
            "JWT唯一标识格式不合法"
        )

    return raw_jti


# ==========================================
# 6. 用户委托凭证解析
# ==========================================

def parse_delegation_token(
    raw_token: object,
) -> str | None:
    """
    校验Java签发的用户委托JWT的基础格式。

    此处只负责格式检查，不负责验证
    委托JWT的签名、有效期及业务权限。

    完整的委托授权验证由Java服务负责。
    """

    # 1. 兼容未携带委托凭证的旧服务JWT
    if raw_token is None:

        return None

    # 2. 校验类型及长度
    if (
        not isinstance(raw_token, str)
        or not raw_token
        or len(raw_token) > 8192
    ):

        raise ServiceAuthenticationError(
            "用户委托凭证格式不合法"
        )

    # 3. 校验JWT三段式结构
    if re.fullmatch(
        r"[A-Za-z0-9_-]+\."
        r"[A-Za-z0-9_-]+\."
        r"[A-Za-z0-9_-]+",
        raw_token,
    ) is None:

        raise ServiceAuthenticationError(
            "用户委托凭证格式不合法"
        )

    # 4. 返回原始凭证
    # 不修改凭证内容，保证后续SHA256摘要一致
    return raw_token


# ==========================================
# 7. JWT签名与声明验证
# ==========================================

def authenticate_service_jwt(
    token: str,
) -> AuthenticatedContext:
    """
    验证Java签发的RS256 Service JWT。

    验证成功后返回可信身份上下文。

    本函数负责：
        1. JWT签名验证。
        2. 签发方及接收方验证。
        3. 令牌类型验证。
        4. JWT有效期验证。
        5. 用户身份解析。
        6. JTI格式验证。
        7. 委托凭证存在时验签并核对内外层用户身份。

    本函数不负责：
        1. Redis防重放。
        2. 用户请求限流。
        3. Agent会话归属校验。
        4. 委托JWT的最终授权验证。
    """

    # ======================================
    # 7.1 基础参数校验
    # ======================================

    if not isinstance(token, str) or not token:

        raise ServiceAuthenticationError(
            "服务JWT不能为空"
        )

    # 防止异常超长令牌消耗过多资源
    if len(token) > 8192:

        raise ServiceAuthenticationError(
            "服务JWT长度不合法"
        )

    # ======================================
    # 7.2 获取RSA公钥
    # ======================================

    public_key = load_public_key()

    # ======================================
    # 7.3 验证签名和基础声明
    # ======================================

    try:

        payload = jwt.decode(

            token,

            # Java服务RSA公钥
            public_key,

            # 只允许RS256签名算法
            algorithms=["RS256"],

            # 校验签发方
            issuer=settings.service_jwt_issuer,

            # 校验接收方
            audience=settings.service_jwt_audience,

            # 允许轻微服务器时间偏差
            leeway=settings.service_jwt_leeway,

            # 必须包含的JWT声明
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

    # ======================================
    # 7.4 验证令牌类型
    # ======================================

    if payload["token_type"] != "service":

        raise ServiceAuthenticationError(
            "令牌类型不合法"
        )

    # ======================================
    # 7.5 验证时间字段
    # ======================================

    issued_at = payload["iat"]

    expires_at = payload["exp"]

    # JWT时间字段必须为整数
    # 使用type避免bool被当作int接受
    if (
        type(issued_at) is not int
        or type(expires_at) is not int
    ):

        raise ServiceAuthenticationError(
            "JWT时间字段不合法"
        )

    # 计算JWT有效期
    duration = expires_at - issued_at

    # 不允许超出配置的最大有效期
    if not 0 < duration <= settings.service_jwt_max_ttl:

        raise ServiceAuthenticationError(
            "服务JWT有效期不合法"
        )

    # ======================================
    # 7.6 提取可信用户身份
    # ======================================

    user_id = parse_user_id(
        payload["sub"]
    )

    # ======================================
    # 7.7 验证JWT唯一标识
    # ======================================

    jti = validate_jti(
        payload["jti"]
    )

    # ======================================
    # 7.8 提取用户委托凭证
    # ======================================

    purpose = payload.get("purpose")
    if "purpose" in payload and (
        purpose != "scheduled_environment" or "delegation_token" in payload
    ):
        raise ServiceAuthenticationError("服务JWT用途不合法")

    delegation_token = None

    # 仅在外层JWT通过签名验证后提取委托凭证
    if "delegation_token" in payload:

        delegation_token = parse_delegation_token(
            payload["delegation_token"]
        )

        # 缺少字段允许兼容旧JWT，
        # 但显式携带null属于非法请求
        if delegation_token is None:

            raise ServiceAuthenticationError(
                "用户委托凭证不能为空"
            )

        # 外层身份负责限流和对话归属，内层身份决定 Java 查询对象。
        # 二者由同一 Java 服务签发，必须在进入 Redis 和 Runtime 之前一致。
        try:
            grant = jwt.decode(
                delegation_token,
                public_key,
                algorithms=["RS256"],
                issuer=settings.service_jwt_issuer,
                audience=settings.delegation_jwt_audience,
                leeway=settings.service_jwt_leeway,
                options={"require": ["sub", "token_type", "delegate", "iat", "exp"]},
            )
        except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
            raise ServiceAuthenticationError("用户委托凭证验证失败") from None
        if (
            grant["token_type"] != "delegation"
            or grant["delegate"] != settings.service_jwt_audience
            or grant["sub"] != str(user_id)
            or grant["aud"] not in (settings.delegation_jwt_audience, [settings.delegation_jwt_audience])
        ):
            raise ServiceAuthenticationError("用户委托身份不匹配")

    # ======================================
    # 7.9 生成不可变认证上下文
    # ======================================

    return AuthenticatedContext(

        service_name=payload["iss"],

        user_id=user_id,

        jti=jti,

        issued_at=issued_at,

        expires_at=expires_at,

        delegation_token=delegation_token,
        purpose=purpose,
    )
