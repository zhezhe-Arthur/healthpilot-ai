
import logging
import math
import time

from redis.exceptions import RedisError

from app.config import settings

from app.infrastructure.cache import (
    build_cache_key,
)

from app.infrastructure.redis_client import (
    get_redis_client,
)

from app.infrastructure.service_auth import (
    AuthenticatedContext,
    ServiceAuthenticationError,
    authenticate_service_jwt,
)


logger = logging.getLogger(__name__)


# 1. JWT 重放异常
class ReplayAttackError(ServiceAuthenticationError):
    """服务JWT已经被使用。"""
    pass


# 2. 防重放服务不可用异常
class ReplayProtectionUnavailableError(RuntimeError):
    """Redis防重放服务不可用。"""
    pass


# 3. 生成防重放Key
def build_replay_key(
    context: AuthenticatedContext,
) -> str:
    """
    根据签发方与JWT唯一标识生成Redis Key。

    注意：
    context必须来自已经通过验签的JWT。
    """

    return build_cache_key(
        "security",
        "jwt_replay",
        context.service_name,
        context.jti,
    )


# 4. 计算防重放记录有效期
def calculate_replay_ttl(
    context: AuthenticatedContext,
) -> int:
    """
    防重放记录需要覆盖JWT的全部剩余有效期，
    包括允许的服务器时间偏差。
    """

    # JWT最后允许通过认证的时间
    valid_until = (
        context.expires_at
        + settings.service_jwt_leeway
    )

    # 当前时间
    now = time.time()

    # 剩余有效时间
    remaining = valid_until - now

    # 避免验签后、Redis操作前令牌已经过期
    if remaining <= 0:

        raise ServiceAuthenticationError(
            "服务JWT已经过期"
        )

    # 向上取整，确保记录不会提前失效
    return math.ceil(remaining)


# 5. 原子登记JWT
def consume_service_jwt(
    context: AuthenticatedContext,
) -> None:
    """
    消费已经通过认证的服务JWT。

    第一次使用：
        Redis写入成功，允许执行。

    重复使用：
        抛出ReplayAttackError。

    Redis不可用：
        抛出ReplayProtectionUnavailableError。

    不允许因为Redis故障而绕过安全保护。
    """

    # 1. 校验内部调用参数
    if not isinstance(
        context,
        AuthenticatedContext,
    ):

        raise TypeError(
            "必须传入AuthenticatedContext"
        )

    # 2. 生成Redis Key
    key = build_replay_key(context)

    # 3. 计算剩余有效期
    ttl = calculate_replay_ttl(context)

    # 4. 执行Redis原子操作
    try:

        client = get_redis_client()

        result = client.set(
            key,
            "1",

            # 只有Key不存在时才写入
            nx=True,

            # 设置记录过期时间
            ex=ttl,
        )

    except RedisError as exc:

        logger.error(
            "JWT防重放服务不可用：%s",
            type(exc).__name__,
        )

        # Fail-Closed：安全服务不可用时拒绝请求
        raise ReplayProtectionUnavailableError(
            "服务认证暂时不可用"
        ) from exc

    # 5. 第一次使用JWT
    if result is True:

        return

    # 6. JWT已经被使用
    if result is None:

        logger.warning(
            "检测到服务JWT重复使用"
        )

        raise ReplayAttackError(
            "服务JWT已经被使用"
        )

    # 7. Redis返回了非预期结果
    # 不使用宽松的bool()转换，避免错误放行
    logger.error(
        "JWT防重放服务返回异常结果"
    )

    raise ReplayProtectionUnavailableError(
        "服务认证暂时不可用"
    )


# 6. 完整服务认证入口
def authenticate_service_request(
    token: str,
) -> AuthenticatedContext:
    """
    完整的服务请求认证流程。

    1. JWT签名验证。
    2. JWT声明验证。
    3. 可信用户身份提取。
    4. Redis防重放保护。
    5. 返回认证上下文。
    """

    # 第一阶段：验证JWT
    context = authenticate_service_jwt(
        token
    )

    # 第二阶段：原子消费JWT
    consume_service_jwt(
        context
    )

    # 第三阶段：返回可信身份
    return context

