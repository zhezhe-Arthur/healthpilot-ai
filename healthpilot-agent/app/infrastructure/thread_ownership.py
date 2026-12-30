
import logging

from uuid import UUID

from app.infrastructure.thread_ownership_repository import (
    ThreadOwnershipRepository,
    ThreadOwnershipStorageError,
)

from app.memory.checkpointer import (
    create_thread_id,
)


logger = logging.getLogger(__name__)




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


# 5. 创建新的会话并绑定归属
def create_owned_thread(
    user_id: int,
    repository: ThreadOwnershipRepository,
) -> str:
    """
    创建新会话，并将会话归属持久化至 MySQL。

    会话 ID 只能由服务端生成。
    """

    validate_user_id(user_id)

    try:

        # 防止极小概率的 UUID 冲突
        for _ in range(3):

            thread_id = create_thread_id()

            created = repository.create(
                thread_id=thread_id,
                user_id=user_id,
            )

            if created:

                return thread_id

        raise ThreadOwnershipUnavailableError(
            "无法创建新的会话"
        )

    except ThreadOwnershipStorageError as exc:

        logger.error(
            "创建会话归属失败：%s",
            type(exc).__name__,
        )

        raise ThreadOwnershipUnavailableError(
            "会话归属服务暂时不可用"
        ) from exc


# 6. 校验已有会话归属
def require_thread_owner(
    user_id: int,
    thread_id: str,
    repository: ThreadOwnershipRepository,
) -> None:
    """
    校验当前用户是否有权访问指定会话。

    会话不存在、已禁用或者属于其他用户，
    均拒绝访问。
    """

    validate_user_id(user_id)

    thread_id = validate_thread_id(
        thread_id
    )

    try:

        owned = repository.is_owner(
            thread_id=thread_id,
            user_id=user_id,
        )

    except ThreadOwnershipStorageError as exc:

        logger.error(
            "查询会话归属失败：%s",
            type(exc).__name__,
        )

        raise ThreadOwnershipUnavailableError(
            "会话归属服务暂时不可用"
        ) from exc

    # 禁止认领不存在的会话
    if not owned:

        raise ThreadAccessDeniedError(
            "会话不存在或无权访问"
        )


# 7. 统一会话授权入口
def resolve_reserved_thread(
    *, user_id: int, thread_id: str, repository: ThreadOwnershipRepository,
) -> str:
    """Claim the Java-reserved UUID once; retries must pass the same owner check."""
    validate_user_id(user_id)
    thread_id = validate_thread_id(thread_id)
    try:
        created = repository.create(thread_id=thread_id, user_id=user_id)
    except ThreadOwnershipStorageError as exc:
        raise ThreadOwnershipUnavailableError("会话归属服务暂时不可用") from exc
    if not created:
        require_thread_owner(user_id=user_id, thread_id=thread_id, repository=repository)
    return thread_id


def resolve_owned_thread(
    user_id: int,
    thread_id: str | None,
    repository: ThreadOwnershipRepository,
) -> str:
    """
    统一处理新会话创建与已有会话授权。

    thread_id 为 None：
        服务端创建新会话。

    thread_id 不为空：
        必须验证已有会话的归属关系。
    """

    if repository is None:

        raise ThreadOwnershipUnavailableError(
            "会话归属服务尚未初始化"
        )

    # 创建新会话
    if thread_id is None:

        return create_owned_thread(
            user_id=user_id,
            repository=repository,
        )

    # 校验已有会话
    require_thread_owner(
        user_id=user_id,
        thread_id=thread_id,
        repository=repository,
    )

    return thread_id
