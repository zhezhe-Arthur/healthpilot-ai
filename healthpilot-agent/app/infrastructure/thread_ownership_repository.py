import logging

from sqlalchemy import text

from sqlalchemy.engine import Engine

from sqlalchemy.exc import (
    IntegrityError,
    SQLAlchemyError,
)


logger = logging.getLogger(__name__)


# 1. 会话归属存储异常
class ThreadOwnershipStorageError(RuntimeError):
    """会话归属数据库操作失败。"""

    pass


# 2. 会话归属数据访问层
class ThreadOwnershipRepository:
    """
    管理 Agent 会话与用户之间的归属关系。

    负责：
        1. 创建会话归属记录。
        2. 校验会话归属。
        3. 禁用会话。
    """

    def __init__(
        self,
        engine: Engine,
    ):

        if engine is None:

            raise ValueError(
                "数据库 Engine 不能为空"
            )

        # 复用已有连接池
        self._engine = engine.execution_options(
            isolation_level="READ COMMITTED"
        )

    # 3. 创建会话归属
    def create(
        self,
        thread_id: str,
        user_id: int,
    ) -> bool:
        """
        创建新的会话归属。

        返回 True：
            创建成功。

        返回 False：
            会话 ID 已存在。

        禁止覆盖已有会话的归属关系。
        """

        statement = text(
            """
            INSERT INTO agent_thread_ownership (
                thread_id,
                user_id,
                active
            )
            VALUES (
                :thread_id,
                :user_id,
                1
            )
            """
        )

        try:
            with self._engine.begin() as connection:
                connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,
                        "user_id": user_id,
                    },
                )
            return True
        except IntegrityError as exc:
            # MySQL 主键或唯一键冲突
            if (
                exc.orig.args
                and exc.orig.args[0] == 1062
            ):
                return False
            logger.error(
                "会话归属数据完整性异常：%s",
                type(exc).__name__,
            )

            raise ThreadOwnershipStorageError(
                "创建会话归属失败"
            ) from exc

        except SQLAlchemyError as exc:

            logger.error(
                "创建会话归属失败：%s",
                type(exc).__name__,
            )

            raise ThreadOwnershipStorageError(
                "创建会话归属失败"
            ) from exc

    # 4. 校验会话归属
    def is_owner(
        self,
        thread_id: str,
        user_id: int,
    ) -> bool:
        """
        判断指定会话是否属于当前用户，
        并且会话仍处于有效状态。
        """

        statement = text(
            """
            SELECT 1
            FROM agent_thread_ownership
            WHERE thread_id = :thread_id
              AND user_id = :user_id
              AND active = 1
            LIMIT 1
            """
        )

        try:
            with self._engine.connect() as connection:
                result = connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,
                        "user_id": user_id,
                    },
                )
                return result.scalar_one_or_none() == 1
        except SQLAlchemyError as exc:
            logger.error(
                "查询会话归属失败：%s",
                type(exc).__name__,
            )
            raise ThreadOwnershipStorageError(
                "查询会话归属失败"
            ) from exc

    # 5. 禁用会话
    def deactivate(
        self,
        thread_id: str,
        user_id: int,
    ) -> bool:
        """
        禁用指定用户的会话。
        禁用后禁止继续访问该会话。
        """
        statement = text(
            """
            UPDATE agent_thread_ownership
            SET active = 0
            WHERE thread_id = :thread_id
              AND user_id = :user_id
              AND active = 1
            """
        )
        try:
            with self._engine.begin() as connection:

                result = connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,
                        "user_id": user_id,
                    },
                )
                return result.rowcount == 1

        except SQLAlchemyError as exc:
            logger.error(
                "禁用会话失败：%s",
                type(exc).__name__,
            )
            raise ThreadOwnershipStorageError(
                "禁用会话失败"
            ) from exc