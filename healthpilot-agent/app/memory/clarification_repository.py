import json
import logging

from typing import Literal

from pydantic import TypeAdapter, ValidationError

from sqlalchemy import text
from sqlalchemy.engine import Engine, Connection
from sqlalchemy.exc import SQLAlchemyError

from app.memory.checkpointer import (
    build_thread_config,
)

from app.memory.clarification import (
    PendingClarification,
)


logger = logging.getLogger(__name__)


# 1. 待澄清消息结构校验器
message_adapter = TypeAdapter(
    tuple[
        tuple[
            Literal["user", "assistant"],
            str,
        ],
        ...,
    ]
)


# 2. 待澄清状态存储异常
class ClarificationStorageError(RuntimeError):
    """待澄清状态数据库操作失败。"""

    pass


# 3. 待澄清状态数据库访问层
class ClarificationRepository:
    """
    持久化已经通过审查的待澄清问答。

    每个 thread_id 对应一个当前待澄清状态。
    """

    def __init__(
        self,
        engine: Engine,
    ):

        if engine is None:

            raise ValueError(
                "数据库 Engine 不能为空"
            )

        self._engine = engine

    # 4. 标准化会话标识
    @staticmethod
    def _key(
        thread_id: str,
    ) -> str:

        config = build_thread_config(
            thread_id
        )

        return config[
            "configurable"
        ]["thread_id"]

    # 5. 保存待澄清状态
    def save(
        self,
        thread_id: str,
        pending: PendingClarification,
    ) -> None:

        thread_id = self._key(
            thread_id
        )

        statement = text(
            """
            INSERT INTO agent_pending_clarifications (
                thread_id,
                messages,
                checkpoint_id,
                checkpoint_ns
            )
            VALUES (
                :thread_id,
                :messages,
                :checkpoint_id,
                :checkpoint_ns
            )
            ON DUPLICATE KEY UPDATE
                messages = :messages,
                checkpoint_id = :checkpoint_id,
                checkpoint_ns = :checkpoint_ns,
                updated_at = CURRENT_TIMESTAMP(6)
            """
        )

        try:

            # 校验消息角色及内容结构
            messages = message_adapter.validate_python(
                pending.messages
            )

            # 序列化为 JSON
            messages_json = json.dumps(
                messages,
                ensure_ascii=False,
            )

            with self._engine.begin() as connection:

                connection.execute(
                    statement,
                    {
                        "thread_id": thread_id,

                        "messages": messages_json,

                        "checkpoint_id": (
                            pending.checkpoint_id
                        ),

                        "checkpoint_ns": (
                            pending.checkpoint_ns
                        ),
                    },
                )

        except (
            SQLAlchemyError,
            ValidationError,
            TypeError,
            ValueError,
        ) as exc:

            logger.error(
                "保存待澄清状态失败：%s",
                type(exc).__name__,
            )

            raise ClarificationStorageError(
                "待澄清状态保存失败"
            ) from exc

    # 6. 查询待澄清状态
    def get(
        self,
        thread_id: str,
    ) -> PendingClarification | None:

        thread_id = self._key(
            thread_id
        )

        statement = text(
            """
            SELECT
                messages,
                checkpoint_id,
                checkpoint_ns
            FROM agent_pending_clarifications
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

                if row is None:
                    return None

                # 反序列化并校验消息结构
                messages = message_adapter.validate_json(
                    row["messages"]
                )

                return PendingClarification(
                    messages=messages,

                    checkpoint_id=row["checkpoint_id"],

                    checkpoint_ns=row["checkpoint_ns"],
                )

        except (
            SQLAlchemyError,
            ValidationError,
            TypeError,
            ValueError,
        ) as exc:

            logger.error(
                "读取待澄清状态失败：%s",
                type(exc).__name__,
            )

            raise ClarificationStorageError(
                "待澄清状态读取失败"
            ) from exc

    # 7. 在已有事务中删除待澄清状态
    @staticmethod
    def remove_in_transaction(
        connection: Connection,
        thread_id: str,
    ) -> None:

        statement = text(
            """
            DELETE FROM agent_pending_clarifications
            WHERE thread_id = :thread_id
            """
        )

        connection.execute(
            statement,
            {
                "thread_id": thread_id,
            },
        )

    # 8. 独立删除待澄清状态
    def remove(
        self,
        thread_id: str,
    ) -> None:

        thread_id = self._key(
            thread_id
        )

        try:

            with self._engine.begin() as connection:

                self.remove_in_transaction(
                    connection,
                    thread_id,
                )

        except SQLAlchemyError as exc:

            logger.error(
                "删除待澄清状态失败：%s",
                type(exc).__name__,
            )

            raise ClarificationStorageError(
                "待澄清状态删除失败"
            ) from exc