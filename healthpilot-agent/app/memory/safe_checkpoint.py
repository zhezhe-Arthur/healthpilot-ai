from threading import RLock

from pydantic import BaseModel, ConfigDict
from app.memory.clarification import ClarificationStore

from app.memory.checkpointer import (
    build_thread_config,
)



# 1. 安全 Checkpoint 数据结构
class SafeCheckpoint(BaseModel):
    """已经被业务层确认安全的状态快照标识。"""

    model_config = ConfigDict(
        # 禁止额外字段
        extra="forbid",
        # 禁止创建后修改字段
        frozen=True,
    )

    # 所属会话
    thread_id: str

    # 已确认安全的状态快照 ID
    checkpoint_id: str

    # Checkpoint 命名空间
    checkpoint_ns: str = ""



# 2. 安全状态注册表
class SafeCheckpointRegistry:
    """
    保存每个会话最后一个已确认安全的 Checkpoint。

    当前使用进程内存实现。

    后续可以替换为数据库持久化实现。
    """

    def __init__(self):
        # 澄清问答不是 Agent State，不登记为安全 Checkpoint。
        self.clarifications = ClarificationStore()
        # key：thread_id
        # value：最后一个安全 Checkpoint
        self._checkpoints: dict[
            str,
            SafeCheckpoint,
        ] = {}

        # 保护字典读写操作
        self._lock = RLock()

    @staticmethod
    def _normalize_thread_id(
        thread_id: str,
    ) -> str:
        """复用已有会话标识校验逻辑。"""

        config = build_thread_config(
            thread_id
        )

        return config[
            "configurable"
        ]["thread_id"]

    # 3. 提交安全状态
    def commit(
        self,
        thread_id: str,
        checkpoint_id: str,
        checkpoint_ns: str = "",
    ) -> SafeCheckpoint:
        """
        更新会话最后一个安全 Checkpoint。

        只能在可信业务层确认本轮执行成功，
        并通过相关安全审查后调用。

        本函数自身不执行安全模型审查。
        """

        # 验证会话标识
        thread_id = (
            self._normalize_thread_id(
                thread_id
            )
        )

        # 验证 Checkpoint 标识
        if (
            not isinstance(
                checkpoint_id,
                str,
            )
            or not checkpoint_id.strip()
        ):

            raise ValueError(
                "checkpoint_id 不能为空"
            )

        # 创建不可变安全状态对象
        checkpoint = SafeCheckpoint(

            thread_id=thread_id,

            checkpoint_id=checkpoint_id,

            checkpoint_ns=checkpoint_ns,
        )

        # 加锁更新安全状态
        with self._lock:

            self.clarifications.remove(thread_id)
            self._checkpoints[
                thread_id
            ] = checkpoint

        return checkpoint

    # 4. 获取最后一个安全状态

    def get(
        self,
        thread_id: str,
    ) -> SafeCheckpoint | None:
        """读取指定会话最后一个安全 Checkpoint。"""

        thread_id = (
            self._normalize_thread_id(
                thread_id
            )
        )

        with self._lock:

            return self._checkpoints.get(
                thread_id
            )

    # 5. 判断是否存在安全状态
    def exists(
        self,
        thread_id: str,
    ) -> bool:

        return self.get(
            thread_id
        ) is not None

    # 6. 删除安全状态指针
    def remove(
        self,
        thread_id: str,
    ) -> None:
        """
        删除指定会话的安全状态指针。

        注意：
        这里只删除注册表中的记录，
        不删除 LangGraph 实际保存的 Checkpoint。
        """

        thread_id = (
            self._normalize_thread_id(
                thread_id
            )
        )

        with self._lock:

            self.clarifications.remove(thread_id)
            self._checkpoints.pop(
                thread_id,
                None,
            )

    # 7. 构造安全状态读取配置
    def build_safe_config(
        self,
        thread_id: str,
    ) -> dict | None:
        """
        构造指定安全 Checkpoint 的 LangGraph 配置。

        不存在安全状态时返回 None。

        调用方不能在返回 None 时直接退回
        最新 Checkpoint，因为最新状态可能不安全。
        """

        checkpoint = self.get(
            thread_id
        )

        if checkpoint is None:

            return None

        return {

            "configurable": {

                "thread_id":
                    checkpoint.thread_id,

                "checkpoint_id":
                    checkpoint.checkpoint_id,

                "checkpoint_ns":
                    checkpoint.checkpoint_ns,
            }
        }



# 8. 公共安全状态注册表实例
# 当前进程内的所有健康咨询请求,复用同一个注册表
safe_checkpoint_registry = (
    SafeCheckpointRegistry()
)


# 9. 会话级执行锁
# 保存每个会话独立的执行锁
_session_locks: dict[str, RLock] = {}

# 保护执行锁字典
_session_locks_guard = RLock()


def get_session_lock(
    thread_id: str,
):
    """
    获取指定会话的执行锁。

    同一个会话的多个请求需要串行执行，
    不同会话仍然可以独立执行。
    """

    config = build_thread_config(
        thread_id
    )

    thread_id = config[
        "configurable"
    ]["thread_id"]

    # 防止多个线程同时创建同一会话的锁
    with _session_locks_guard:

        if thread_id not in _session_locks:

            _session_locks[thread_id] = RLock()

        return _session_locks[thread_id]


# 10. 获取安全执行起点

def prepare_safe_execution(
    agent,
    thread_id: str,
    *,
    registry: SafeCheckpointRegistry | None = None,
) -> dict:
    """
    为 Health Agent 准备安全执行配置。

    调用方必须持有对应的会话执行锁。

    存在安全状态：
        从指定安全 Checkpoint 继续执行。

    不存在安全状态：
        确认并清除未经提交的历史状态。
    """

    if registry is None:

        registry = safe_checkpoint_registry

    # 创建普通会话配置
    config = build_thread_config(
        thread_id
    )

    thread_id = config[
        "configurable"
    ]["thread_id"]

    # 优先获取最后一个安全状态
    safe_config = registry.build_safe_config(
        thread_id
    )

    # 情况1：存在安全 Checkpoint

    if safe_config is not None:

        # 确认实际 Checkpoint 仍然存在
        snapshot = agent.get_state(
            safe_config
        )

        expected_id = safe_config[
            "configurable"
        ]["checkpoint_id"]

        actual_id = snapshot.config.get(
            "configurable",
            {},
        ).get("checkpoint_id")

        # 安全指针指向的状态不存在
        # 禁止自动退回最新状态
        if (
            actual_id != expected_id
            or not snapshot.values
            or snapshot.next
            or snapshot.tasks
        ):

            raise RuntimeError(
                "安全 Checkpoint 不存在或未完成"
            )

        return safe_config

    # 情况2：没有安全 Checkpoint
    # 获取 Agent 实际使用的 Checkpointer
    checkpointer = getattr(
        agent,
        "checkpointer",
        None,
    )

    if checkpointer is None:

        raise RuntimeError(
            "Health Agent 未配置 Checkpointer"
        )

    # 检查当前会话是否已经存在物理状态
    saved_checkpoint = checkpointer.get_tuple(
        config
    )

    if saved_checkpoint is not None:

        # 所有历史均未被注册表确认安全
        # 当前开发阶段直接清除该会话状态
        checkpointer.delete_thread(
            thread_id
        )

        # 确认清理成功后才能继续执行
        if checkpointer.get_tuple(config) is not None:

            raise RuntimeError(
                "未提交的 Checkpoint 清理失败"
            )

    # 新会话或清理后的会话
    # 可以使用普通 thread_id 开始执行
    return config


# 11. 提交已经确认安全的执行状态

def invoke_checkpointed_agent(agent, state: dict, *, config: dict) -> tuple[dict, dict]:
    """捕获本次调用的输出及末尾 Checkpoint，禁止查询最新物理分支。"""
    events = agent.invoke(
        state, config=config, stream_mode=["values", "checkpoints"],
    )
    result = None
    checkpoint = None
    for mode, value in events:
        if mode == "values":
            result = value
        elif mode == "checkpoints":
            checkpoint = value
    if (
        not isinstance(result, dict)
        or not isinstance(checkpoint, dict)
        or checkpoint.get("next")
        or checkpoint.get("tasks")
        or not checkpoint.get("values")
        or any(checkpoint["values"].get(key) != value for key, value in result.items())
    ):
        raise RuntimeError("未获得本次完整执行的 Checkpoint")
    initial = config["configurable"]
    completed = checkpoint["config"]["configurable"]
    if (
        completed.get("thread_id") != initial["thread_id"]
        or completed.get("checkpoint_ns", "") != initial.get("checkpoint_ns", "")
        or not completed.get("checkpoint_id")
        or completed["checkpoint_id"] == initial.get("checkpoint_id")
    ):
        raise RuntimeError("Checkpoint 不属于本次会话执行")
    return result, checkpoint


def commit_agent_checkpoint(
    agent,
    thread_id: str,
    *,
    checkpoint: dict,
    registry: SafeCheckpointRegistry | None = None,
) -> SafeCheckpoint:
    """
    提交 Agent 本轮已经完成的状态。

    调用条件：

    1. Agent 执行成功。
    2. 安全中间件已经通过。
    3. Runtime 已获取有效回复。
    4. 当前会话执行锁仍然被持有。
    """

    if registry is None:

        registry = safe_checkpoint_registry

    config = build_thread_config(
        thread_id
    )

    thread_id = config["configurable"]["thread_id"]
    config = checkpoint["config"]
    expected = config["configurable"]
    if (
        expected.get("thread_id") != thread_id
        or not expected.get("checkpoint_id")
        or not checkpoint.get("values")
        or checkpoint.get("next")
        or checkpoint.get("tasks")
    ):
        raise RuntimeError("本次执行 Checkpoint 无效")

    # 仅核验本次 invoke 发出的明确快照；其他分支即使更新也不能被提交。
    snapshot = agent.get_state(
        config
    )

    # 尚有待执行任务时不能提交
    if (
        not snapshot.values
        or snapshot.next
        or snapshot.tasks
        or snapshot.values != checkpoint["values"]
    ):

        raise RuntimeError(
            "Agent 状态尚未完整执行或与本次执行不符"
        )

    configurable = snapshot.config.get(
        "configurable",
        {},
    )

    checkpoint_id = configurable.get(
        "checkpoint_id"
    )

    # 不允许提交没有明确标识的状态
    if (
        checkpoint_id != expected["checkpoint_id"]
        or configurable.get("thread_id") != thread_id
        or configurable.get("checkpoint_ns", "") != expected.get("checkpoint_ns", "")
    ):

        raise RuntimeError(
            "未获取有效 Checkpoint ID"
        )

    # 更新最后一个安全状态指针
    return registry.commit(

        thread_id=thread_id,

        checkpoint_id=checkpoint_id,

        checkpoint_ns=configurable.get(
            "checkpoint_ns",
            "",
        ),
    )
