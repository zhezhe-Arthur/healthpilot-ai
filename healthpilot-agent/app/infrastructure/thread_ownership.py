
import logging

from uuid import UUID, uuid4

from redis.exceptions import RedisError

from app.infrastructure.cache import (
    build_cache_key,
)

from app.infrastructure.redis_client import (
    get_redis_client,
)

from app.memory.checkpointer import (
    create_thread_id,
)


logger = logging.getLogger(__name__)

# Checkpointer 与安全指针仅存在当前进程。重启后拒绝旧会话，不能静默
# 将 Redis 中残留的归属记录当作有历史的活跃会话。仍仅支持单 Worker。
_STATE_EPOCH = uuid4().hex


def _owner_record(user_id: int) -> str:
    return f"{user_id}:{_STATE_EPOCH}"


# 1. 会话权限异常
class ThreadAccessDeniedError(RuntimeError):
    """当前用户无权访问指定会话。"""
    pass


# 2. 会话归属服务不可用
class ThreadOwnershipUnavailableError(RuntimeError):
    """会话归属服务暂时不可用。"""
    pass


# 3. 校验用户ID
def validate_user_id(user_id: int) -> None:

    if (
        type(user_id) is not int
        or not 0 < user_id <= 9223372036854775807
    ):

        raise ValueError("用户ID不合法")


# 4. 校验会话ID
def validate_thread_id(thread_id: str) -> str:
    """
    HTTP接口只接受服务端签发的标准UUID4。
    """

    if not isinstance(thread_id, str):

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        )

    try:

        parsed = UUID(thread_id)

    except ValueError as exc:

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        ) from exc

    if (
        str(parsed) != thread_id
        or parsed.version != 4
    ):

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        )

    return thread_id


# 5. 生成Redis Key
def build_thread_owner_key(
    thread_id: str,
) -> str:

    return build_cache_key(
        "security",
        "thread_owner",
        validate_thread_id(thread_id),
    )


# 6. 创建新会话并绑定归属
def create_owned_thread(
    user_id: int,
) -> str:
    """
    创建新的会话并绑定到指定用户。

    不接受外部传入的thread_id，
    必须由服务端生成。
    """

    validate_user_id(user_id)

    try:

        client = get_redis_client()

        # 极少数UUID冲突情况下重新生成
        for _ in range(3):

            thread_id = create_thread_id()

            key = build_thread_owner_key(
                thread_id
            )

            # 原子创建归属记录
            result = client.set(
                key,
                _owner_record(user_id),
                nx=True,
            )

            if result is True:

                return thread_id

            # Key已存在，重新生成UUID
            if result is None:

                continue

            # 异常Redis响应
            raise ThreadOwnershipUnavailableError(
                "会话归属服务暂时不可用"
            )

    except RedisError as exc:

        logger.error(
            "创建会话归属失败：%s",
            type(exc).__name__,
        )

        raise ThreadOwnershipUnavailableError(
            "会话归属服务暂时不可用"
        ) from exc

    # 连续三次创建失败
    raise ThreadOwnershipUnavailableError(
        "无法创建新的会话"
    )


# 7. 校验已有会话归属
def require_thread_owner(
    user_id: int,
    thread_id: str,
) -> None:
    """
    校验指定会话是否属于当前用户。

    会话不存在：
        拒绝。

    属于其他用户：
        拒绝。

    Redis不可用：
        拒绝并返回服务异常。
    """

    validate_user_id(user_id)

    key = build_thread_owner_key(
        thread_id
    )

    try:

        client = get_redis_client()

        owner = client.get(key)

    except RedisError as exc:

        logger.error(
            "查询会话归属失败：%s",
            type(exc).__name__,
        )

        raise ThreadOwnershipUnavailableError(
            "会话归属服务暂时不可用"
        ) from exc

    # 不允许认领未知会话
    if owner is None:

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        )

    # 当前Redis配置decode_responses=True
    # 因此owner应为字符串
    if not isinstance(owner, str):

        raise ThreadOwnershipUnavailableError(
            "会话归属数据异常"
        )

    # 检查会话所有者
    if owner != _owner_record(user_id):

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        )


# 8. 统一会话授权入口
def resolve_owned_thread(
    user_id: int,
    thread_id: str | None,
) -> str:
    """
    None表示新建会话。

    已有thread_id必须验证归属，
    禁止自动绑定未知会话。
    """

    if thread_id is None:

        return create_owned_thread(
            user_id
        )

    require_thread_owner(
        user_id,
        thread_id,
    )

    return thread_id
