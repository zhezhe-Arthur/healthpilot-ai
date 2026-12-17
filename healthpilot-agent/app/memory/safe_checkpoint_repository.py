import logging

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from app.memory.clarification_repository import ClarificationRepository


logger = logging.getLogger(__name__)


# 1. 安全状态存储异常
class SafeCheckpointStorageError(RuntimeError):
    """安全 Checkpoint 数据库存储异常。"""

    pass


# 2. 安全指针数据库记录
@dataclass(frozen=True)
class SafeCheckpointRecord:
    """从数据库读取的安全 Checkpoint 指针。"""

    thread_id: str

    checkpoint_id: str

    checkpoint_ns: str


# 3. 安全 Checkpoint 数据访问层
class SafeCheckpointRepository:
    """
    负责安全 Checkpoint 指针的数据库操作。

    仅负责：
        1. 保存安全指针。
        2. 查询安全指针。
        3. 删除安全指针。

    不负责：
        1. 判断模型输出是否安全。
        2. 执行 Agent。
        3. 删除 LangGraph 物理 Checkpoint。
    """

    def __init__(
        self,
        engine: Engine,
    ):

        if engine is None:

            raise ValueError(
                "数据库 Engine 不能为空"
            )

        # 复用原有连接池，
        # 为业务 Repository 启用真实数据库事务
        self._engine = engine.execution_options(
            isolation_level="READ COMMITTED"
        )

        # 创建待澄清状态 Repository
        self.clarifications = ClarificationRepository(
            self._engine
        )

    # 4. 保存或更新安全指针
    def save(
        self,
        record: SafeCheckpointRecord,
    ) -> None:
        """
        保存最后一次通过安全审查的 Checkpoint。

        新会话插入记录，
        已有会话更新对应的安全指针。
        """
        statement = text(
            """
            INSERT INTO agent_safe_checkpoints (
                thread_id,
                checkpoint_id,
                checkpoint_ns
            )
            VALUES (
                :thread_id,
                :checkpoint_id,
                :checkpoint_ns
            )
            ON DUPLICATE KEY UPDATE
                checkpoint_id = :checkpoint_id,
                checkpoint_ns = :checkpoint_ns,
                updated_at = CURRENT_TIMESTAMP(6)
            """
        )
        try:
            with self._engine.begin() as connection:

                connection.execute(
                    statement,
                    {
                        "thread_id": record.thread_id,

                        "checkpoint_id": (
                            record.checkpoint_id
                        ),

                        "checkpoint_ns": (
                            record.checkpoint_ns
                        ),
                    },
                )
                # 在同一数据库事务中
                # 清除已经消费的待澄清状态
                self.clarifications.remove_in_transaction(
                    connection,
                    record.thread_id,
                )
        except SQLAlchemyError as exc:
            logger.error(
                "保存安全 Checkpoint 指针失败：%s",
                type(exc).__name__,
            )

            raise SafeCheckpointStorageError(
                "安全 Checkpoint 指针保存失败"
            ) from exc

    # 5. 查询安全指针
    def get(
        self,
        thread_id: str,
    ) -> SafeCheckpointRecord | None:
        """
        查询指定会话最后一次安全提交的状态指针。
        """

        statement = text(
            """
            SELECT
                thread_id,
                checkpoint_id,
                checkpoint_ns
            FROM agent_safe_checkpoints
            WHERE thread_id = :thread_id
            """
        )

        try:
            with self._engine.connect() as connection:

                result = connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,
                    },
                )
                row = result.mappings().one_or_none()
                # 当前会话尚未提交过安全状态
                if row is None:
                    return None
                return SafeCheckpointRecord(
                    thread_id=row["thread_id"],
                    checkpoint_id=row["checkpoint_id"],
                    checkpoint_ns=row["checkpoint_ns"],
                )

        except SQLAlchemyError as exc:
            logger.error(
                "查询安全 Checkpoint 指针失败：%s",
                type(exc).__name__,
            )
            raise SafeCheckpointStorageError(
                "安全 Checkpoint 指针查询失败"
            ) from exc

    # 6. 删除安全指针
    def remove(
        self,
        thread_id: str,
    ) -> None:
        """
        删除指定会话的安全指针。

        保留 LangGraph 物理 Checkpoint。
        """

        statement = text(
            """
            DELETE FROM agent_safe_checkpoints
            WHERE thread_id = :thread_id
            """
        )
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,
                    },
                )
                # 同步清除关联的待澄清状态
                self.clarifications.remove_in_transaction(
                    connection,
                    thread_id,
                )
        except SQLAlchemyError as exc:
            logger.error(
                "删除安全 Checkpoint 指针失败：%s",
                type(exc).__name__,
            )
            raise SafeCheckpointStorageError(
                "安全 Checkpoint 指针删除失败"
            ) from exc