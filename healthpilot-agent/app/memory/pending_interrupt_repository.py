import json
import logging

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine, Connection
from sqlalchemy.exc import SQLAlchemyError

from app.memory.checkpointer import (
    build_thread_config,
)
from app.memory.safe_checkpoint_repository import (
    SafeCheckpointRecord,
    SafeCheckpointRepository,
)


logger = logging.getLogger(__name__)


# 1. Interrupt 持久化状态
class InterruptStatus(StrEnum):

    WAITING_DECISION = "WAITING_DECISION"

    RESUMING = "RESUMING"

    COMPLETED = "COMPLETED"


# 2. 存储异常
class PendingInterruptStorageError(RuntimeError):
    pass


# 3. 状态冲突异常
class PendingInterruptConflictError(RuntimeError):
    pass


# 4. 会话访问异常
class PendingInterruptAccessError(RuntimeError):
    pass


# 5. 待审批数据库记录
@dataclass(frozen=True)
class PendingInterruptRecord:

    thread_id: str

    proposal_id: str

    interrupt_id: str

    checkpoint_id: str

    checkpoint_ns: str

    base_checkpoint_id: str | None

    base_checkpoint_ns: str

    proposal_payload: dict = field(
        repr=False
    )

    status: InterruptStatus = (
        InterruptStatus.WAITING_DECISION
    )

    decision_id: int | None = None

    decision_version: int | None = None

    decision_result: dict | None = field(
        default=None,
        repr=False,
    )

    completed_checkpoint_id: str | None = None

    resume_response: dict | None = field(
        default=None,
        repr=False,
    )


# 6. 待审批状态数据访问层
class PendingInterruptRepository:

    MAX_JSON_BYTES = 128 * 1024

    MAX_BIGINT = 9223372036854775807

    def __init__(
        self,
        engine: Engine,
    ):

        if engine is None:

            raise ValueError(
                "数据库 Engine 不能为空"
            )

        self._engine = engine.execution_options(
            isolation_level="READ COMMITTED"
        )

    # 基础辅助方法
    @contextmanager
    def _transaction(self):

        try:

            with self._engine.begin() as connection:

                yield connection

        except SQLAlchemyError as exc:

            logger.error(
                "Interrupt 数据库操作失败：%s",
                type(exc).__name__,
            )

            raise PendingInterruptStorageError(
                "待审批状态数据库操作失败"
            ) from None

    @staticmethod
    def _thread_key(
        thread_id: str,
    ) -> str:

        return build_thread_config(
            thread_id
        )["configurable"]["thread_id"]

    @staticmethod
    def _proposal_key(
        proposal_id: str,
    ) -> str:

        if not isinstance(proposal_id, str):

            raise ValueError(
                "提案标识不合法"
            )

        try:

            value = UUID(proposal_id)

        except ValueError:

            raise ValueError(
                "提案标识不合法"
            ) from None

        if (
            value.version != 4
            or str(value) != proposal_id
        ):

            raise ValueError(
                "提案标识必须为标准 UUID4"
            )

        return proposal_id

    @staticmethod
    def _validate_identifier(
        value: str,
        max_length: int,
        *,
        allow_empty: bool = False,
    ) -> None:

        if not isinstance(value, str):

            raise ValueError("标识类型不合法")

        if len(value) > max_length:

            raise ValueError("标识长度超出限制")

        if not allow_empty and not value.strip():

            raise ValueError("标识不能为空")

    @classmethod
    def _validate_decision(
        cls,
        decision_id: int,
        decision_version: int,
    ) -> None:

        if (
            type(decision_id) is not int
            or not 1 <= decision_id <= cls.MAX_BIGINT
        ):

            raise ValueError(
                "审批ID不合法"
            )

        if (
            type(decision_version) is not int
            or not 0 <= decision_version <= cls.MAX_BIGINT
        ):

            raise ValueError(
                "审批版本不合法"
            )

    # 7. JSON 序列化
    @classmethod
    def _encode_json(
        cls,
        value: dict,
    ) -> str:

        if not isinstance(value, dict):

            raise ValueError(
                "持久化数据必须为JSON对象"
            )

        try:

            result = json.dumps(
                value,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )

        except (
            TypeError,
            ValueError,
            RecursionError,
        ):

            raise ValueError(
                "持久化数据不能转换为JSON"
            ) from None

        if (
            len(result.encode("utf-8"))
            > cls.MAX_JSON_BYTES
        ):

            raise ValueError(
                "持久化JSON数据超过大小限制"
            )

        return result

    # 8. JSON 反序列化
    @classmethod
    def _decode_json(
        cls,
        value,
    ) -> dict:

        if isinstance(value, (str, bytes)):

            value = json.loads(value)

        # 重新校验数据库返回的内容
        return json.loads(
            cls._encode_json(value)
        )

    # 9. 锁定并校验会话归属
    @classmethod
    def _lock_owner(
        cls,
        connection: Connection,
        thread_id: str,
        user_id: int,
    ) -> None:

        if (
            type(user_id) is not int
            or not 1 <= user_id <= cls.MAX_BIGINT
        ):

            raise ValueError("用户ID不合法")

        statement = text(
            """
            SELECT user_id
            FROM agent_thread_ownership
            WHERE thread_id = :thread_id
              AND user_id = :user_id
              AND active = 1
            FOR UPDATE
            """
        )

        owner = connection.execute(
            statement,
            {
                "thread_id": thread_id,
                "user_id": user_id,
            },
        ).scalar_one_or_none()

        if owner is None:

            raise PendingInterruptAccessError(
                "当前会话不可访问"
            )

    # 10. 读取 Interrupt 数据库记录
    @classmethod
    def _read(
        cls,
        connection: Connection,
        thread_id: str,
    ) -> PendingInterruptRecord | None:

        statement = text(
            """
            SELECT *
            FROM agent_pending_interrupts
            WHERE thread_id = :thread_id
            FOR UPDATE
            """
        )

        row = connection.execute(
            statement,
            {"thread_id": thread_id},
        ).mappings().one_or_none()

        if row is None:

            return None

        try:

            return PendingInterruptRecord(

                thread_id=row["thread_id"],

                proposal_id=row["proposal_id"],

                interrupt_id=row["interrupt_id"],

                checkpoint_id=row["checkpoint_id"],

                checkpoint_ns=row["checkpoint_ns"],

                base_checkpoint_id=(
                    row["base_checkpoint_id"]
                ),

                base_checkpoint_ns=(
                    row["base_checkpoint_ns"]
                ),

                proposal_payload=cls._decode_json(
                    row["proposal_payload"]
                ),

                status=InterruptStatus(
                    row["status"]
                ),

                decision_id=row["decision_id"],

                decision_version=row["decision_version"],

                decision_result=(
                    cls._decode_json(
                        row["decision_result"]
                    )
                    if row["decision_result"] is not None
                    else None
                ),

                completed_checkpoint_id=(
                    row["completed_checkpoint_id"]
                ),

                resume_response=(
                    cls._decode_json(
                        row["resume_response"]
                    )
                    if row["resume_response"] is not None
                    else None
                ),
            )

        except (
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
        ):

            raise PendingInterruptStorageError(
                "待审批记录结构不合法"
            ) from None

    # 11. 校验暂停前安全指针
    @staticmethod
    def _require_base_checkpoint(
        connection: Connection,
        record: PendingInterruptRecord,
    ) -> None:

        row = connection.execute(
            text(
                """
                SELECT checkpoint_id, checkpoint_ns
                FROM agent_safe_checkpoints
                WHERE thread_id = :thread_id
                FOR UPDATE
                """
            ),
            {
                "thread_id": record.thread_id,
            },
        ).mappings().one_or_none()

        actual = (

            (
                row["checkpoint_id"],
                row["checkpoint_ns"],
            )

            if row is not None

            else (None, "")
        )

        expected = (
            record.base_checkpoint_id,
            record.base_checkpoint_ns,
        )

        if actual != expected:

            raise PendingInterruptConflictError(
                "暂停前的安全状态已经发生变化"
            )

    # 12. 获取指定提案
    @classmethod
    def _require_proposal(
        cls,
        connection: Connection,
        thread_id: str,
        proposal_id: str,
    ) -> PendingInterruptRecord:

        record = cls._read(
            connection,
            thread_id,
        )

        if (
            record is None
            or record.proposal_id != proposal_id
        ):

            raise PendingInterruptConflictError(
                "待审批提案不存在或已发生变化"
            )

        return record

    # 正式业务数据库操作
    # 13. 查询当前会话待审批状态
    def get(
        self,
        thread_id: str,
        user_id: int,
    ) -> PendingInterruptRecord | None:

        thread_id = self._thread_key(
            thread_id
        )

        with self._transaction() as connection:

            self._lock_owner(
                connection,
                thread_id,
                user_id,
            )

            return self._read(
                connection,
                thread_id,
            )

    # 14. 保存新的暂停状态
    def save_waiting(
        self,
        record: PendingInterruptRecord,
        user_id: int,
    ) -> PendingInterruptRecord:

        thread_id = self._thread_key(
            record.thread_id
        )

        self._proposal_key(
            record.proposal_id
        )

        self._validate_identifier(
            record.interrupt_id,
            150,
        )

        self._validate_identifier(
            record.checkpoint_id,
            150,
        )

        self._validate_identifier(
            record.checkpoint_ns,
            2000,
            allow_empty=True,
        )

        self._validate_identifier(
            record.base_checkpoint_ns,
            2000,
            allow_empty=True,
        )

        if record.base_checkpoint_id is not None:

            self._validate_identifier(
                record.base_checkpoint_id,
                150,
            )

            if (
                record.base_checkpoint_id
                == record.checkpoint_id
            ):

                raise ValueError(
                    "暂停状态不能等于原安全状态"
                )

        elif record.base_checkpoint_ns != "":

            raise ValueError(
                "初次会话安全状态不合法"
            )

        if (
            record.status
            != InterruptStatus.WAITING_DECISION
            or record.decision_id is not None
            or record.decision_version is not None
            or record.decision_result is not None
            or record.completed_checkpoint_id is not None
            or record.resume_response is not None
        ):

            raise ValueError(
                "只能创建初始待审批记录"
            )

        payload = self._encode_json(
            record.proposal_payload
        )

        record = replace(
            record,
            thread_id=thread_id,
            proposal_payload=json.loads(payload),
        )

        with self._transaction() as connection:

            self._lock_owner(
                connection,
                thread_id,
                user_id,
            )

            existing = self._read(
                connection,
                thread_id,
            )

            # 相同提案重复保存时返回原记录
            if existing is not None:

                if (
                    existing.proposal_id
                    == record.proposal_id
                    and existing.interrupt_id
                    == record.interrupt_id
                    and existing.checkpoint_id
                    == record.checkpoint_id
                    and existing.checkpoint_ns
                    == record.checkpoint_ns
                    and existing.base_checkpoint_id
                    == record.base_checkpoint_id
                    and existing.base_checkpoint_ns
                    == record.base_checkpoint_ns
                    and self._encode_json(
                        existing.proposal_payload
                    ) == payload
                ):

                    return existing

                raise PendingInterruptConflictError(
                    "当前会话已存在未清理的审批记录"
                )

            # 确认原有安全指针尚未发生变化
            self._require_base_checkpoint(
                connection,
                record,
            )

            connection.execute(
                text(
                    """
                    INSERT INTO agent_pending_interrupts (
                        thread_id,
                        proposal_id,
                        interrupt_id,
                        checkpoint_id,
                        checkpoint_ns,
                        base_checkpoint_id,
                        base_checkpoint_ns,
                        proposal_payload
                    )
                    VALUES (
                        :thread_id,
                        :proposal_id,
                        :interrupt_id,
                        :checkpoint_id,
                        :checkpoint_ns,
                        :base_checkpoint_id,
                        :base_checkpoint_ns,
                        :proposal_payload
                    )
                    """
                ),
                {
                    "thread_id": thread_id,

                    "proposal_id": record.proposal_id,

                    "interrupt_id": record.interrupt_id,

                    "checkpoint_id": record.checkpoint_id,

                    "checkpoint_ns": record.checkpoint_ns,

                    "base_checkpoint_id": (
                        record.base_checkpoint_id
                    ),

                    "base_checkpoint_ns": (
                        record.base_checkpoint_ns
                    ),

                    "proposal_payload": payload,
                },
            )

            return record

    # 15. 接收可信审批结果，准备恢复
    def begin_resume(
        self,
        thread_id: str,
        user_id: int,
        proposal_id: str,
        decision_id: int,
        decision_version: int,
        decision_result: dict,
    ) -> PendingInterruptRecord:

        thread_id = self._thread_key(thread_id)

        proposal_id = self._proposal_key(
            proposal_id
        )

        self._validate_decision(
            decision_id,
            decision_version,
        )

        result_json = self._encode_json(
            decision_result
        )

        decision_result = json.loads(
            result_json
        )

        # 仅允许已经结束的正式审批结果
        if set(decision_result) != {
            "status",
            "resultReference",
        }:

            raise ValueError(
                "审批结果结构不合法"
            )

        status = decision_result["status"]

        if status not in (
            "APPROVED",
            "REJECTED",
            "EXPIRED",
            "STALE",
        ):

            raise ValueError(
                "审批尚未进入终态"
            )

        reference = decision_result[
            "resultReference"
        ]

        if status == "APPROVED":

            if not isinstance(reference, dict):

                raise ValueError(
                    "审批通过但缺少执行结果"
                )

        elif reference is not None:

            raise ValueError(
                "非通过审批不能包含执行结果"
            )

        with self._transaction() as connection:

            self._lock_owner(
                connection,
                thread_id,
                user_id,
            )

            record = self._require_proposal(
                connection,
                thread_id,
                proposal_id,
            )

            # 已经收到过审批结果
            if record.status in (
                InterruptStatus.RESUMING,
                InterruptStatus.COMPLETED,
            ):

                if (
                    record.decision_id != decision_id
                    or record.decision_version != decision_version
                    or self._encode_json(
                        record.decision_result
                    ) != result_json
                ):

                    raise PendingInterruptConflictError(
                        "重复恢复请求的审批结果不一致"
                    )

                if (
                    record.status
                    == InterruptStatus.RESUMING
                ):

                    self._require_base_checkpoint(
                        connection,
                        record,
                    )

                return record

            self._require_base_checkpoint(
                connection,
                record,
            )

            # 正式绑定审批结果
            connection.execute(
                text(
                    """
                    UPDATE agent_pending_interrupts
                    SET status = 'RESUMING',
                        decision_id = :decision_id,
                        decision_version = :decision_version,
                        decision_result = :decision_result
                    WHERE thread_id = :thread_id
                      AND proposal_id = :proposal_id
                      AND status = 'WAITING_DECISION'
                    """
                ),
                {
                    "thread_id": thread_id,

                    "proposal_id": proposal_id,

                    "decision_id": decision_id,

                    "decision_version": decision_version,

                    "decision_result": result_json,
                },
            )

            return replace(
                record,
                status=InterruptStatus.RESUMING,
                decision_id=decision_id,
                decision_version=decision_version,
                decision_result=decision_result,
            )

    # 16. 恢复完成并原子提交安全状态
    def complete_resume(
        self,
        thread_id: str,
        user_id: int,
        proposal_id: str,
        decision_id: int,
        decision_version: int,
        completed_checkpoint: SafeCheckpointRecord,
        resume_response: dict,
    ) -> PendingInterruptRecord:

        thread_id = self._thread_key(thread_id)

        proposal_id = self._proposal_key(
            proposal_id
        )

        self._validate_decision(
            decision_id,
            decision_version,
        )

        response_json = self._encode_json(
            resume_response
        )

        resume_response = json.loads(
            response_json
        )

        if resume_response.get("status") != "READY":

            raise ValueError(
                "只能提交已完成的安全业务响应"
            )

        if completed_checkpoint.thread_id != thread_id:

            raise ValueError(
                "完成状态不属于当前会话"
            )

        self._validate_identifier(
            completed_checkpoint.checkpoint_id,
            150,
        )

        with self._transaction() as connection:

            self._lock_owner(
                connection,
                thread_id,
                user_id,
            )

            record = self._require_proposal(
                connection,
                thread_id,
                proposal_id,
            )

            if (
                record.decision_id != decision_id
                or record.decision_version != decision_version
            ):

                raise PendingInterruptConflictError(
                    "审批结果绑定不一致"
                )

            if (
                completed_checkpoint.checkpoint_ns
                != record.checkpoint_ns
            ):

                raise PendingInterruptConflictError(
                    "完成状态命名空间不一致"
                )

            # 幂等重复完成
            if record.status == InterruptStatus.COMPLETED:

                if (
                    record.completed_checkpoint_id
                    != completed_checkpoint.checkpoint_id
                    or self._encode_json(
                        record.resume_response
                    ) != response_json
                ):

                    raise PendingInterruptConflictError(
                        "恢复结果已经提交且内容不一致"
                    )

                return record

            if record.status != InterruptStatus.RESUMING:

                raise PendingInterruptConflictError(
                    "当前审批尚未进入恢复阶段"
                )

            if completed_checkpoint.checkpoint_id in (
                record.checkpoint_id,
                record.base_checkpoint_id,
            ):

                raise PendingInterruptConflictError(
                    "恢复后未产生新的完成状态"
                )

            self._require_base_checkpoint(
                connection,
                record,
            )

            # 同一事务内提交安全指针
            SafeCheckpointRepository.save_in_transaction(
                connection,
                completed_checkpoint,
            )

            # 同一事务内提交恢复结果
            connection.execute(
                text(
                    """
                    UPDATE agent_pending_interrupts
                    SET status = 'COMPLETED',
                        completed_checkpoint_id =
                            :completed_checkpoint_id,
                        resume_response = :resume_response
                    WHERE thread_id = :thread_id
                      AND proposal_id = :proposal_id
                      AND status = 'RESUMING'
                    """
                ),
                {
                    "thread_id": thread_id,

                    "proposal_id": proposal_id,

                    "completed_checkpoint_id": (
                        completed_checkpoint.checkpoint_id
                    ),

                    "resume_response": response_json,
                },
            )

            return replace(
                record,
                status=InterruptStatus.COMPLETED,
                completed_checkpoint_id=(
                    completed_checkpoint.checkpoint_id
                ),
                resume_response=resume_response,
            )

    # 17. Java 确认已保存最终回复后清理记录
    def acknowledge_completion(
        self,
        thread_id: str,
        user_id: int,
        proposal_id: str,
        decision_id: int,
        decision_version: int,
    ) -> bool:

        thread_id = self._thread_key(thread_id)

        proposal_id = self._proposal_key(
            proposal_id
        )

        self._validate_decision(
            decision_id,
            decision_version,
        )

        with self._transaction() as connection:

            self._lock_owner(
                connection,
                thread_id,
                user_id,
            )

            result = connection.execute(
                text(
                    """
                    DELETE FROM agent_pending_interrupts
                    WHERE thread_id = :thread_id
                      AND proposal_id = :proposal_id
                      AND decision_id = :decision_id
                      AND decision_version = :decision_version
                      AND status = 'COMPLETED'
                    """
                ),
                {
                    "thread_id": thread_id,

                    "proposal_id": proposal_id,

                    "decision_id": decision_id,

                    "decision_version": decision_version,
                },
            )

            return result.rowcount == 1