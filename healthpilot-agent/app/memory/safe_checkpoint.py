import logging
from threading import RLock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import BaseModel, ConfigDict
from app.memory.clarification import ClarificationStore

from app.memory.checkpointer import (
    build_thread_config,
)

from app.memory.safe_checkpoint_repository import (
    SafeCheckpointRepository,
    SafeCheckpointRecord,
)
from dataclasses import dataclass, field

from langgraph.types import Interrupt


from app.schemas.agent_approval import (
    ApprovalInterruptPayload,
)

from langgraph.types import Command

logger = logging.getLogger(__name__)


def _normalize_parallel_tool_messages(messages: list) -> list:
    """按对应 AI 消息的 tool_calls 顺序比较同批并行工具回复。

    MySQL 聚合 pending writes 时不保证返回顺序。仅允许完整、唯一且
    属于同一 AI 消息的工具结果调整比较顺序，其余消息原样保留。
    """
    normalized = []
    index = 0
    while index < len(messages):
        message = messages[index]
        normalized.append(message)
        index += 1
        if not isinstance(message, AIMessage) or not message.tool_calls:
            continue

        start = index
        while index < len(messages) and isinstance(messages[index], ToolMessage):
            index += 1
        replies = messages[start:index]
        call_ids = [call.get("id") for call in message.tool_calls]
        reply_ids = [reply.tool_call_id for reply in replies]
        if (
            len(call_ids) == len(reply_ids)
            and all(isinstance(call_id, str) and call_id for call_id in call_ids)
            and len(set(call_ids)) == len(call_ids)
            and len(set(reply_ids)) == len(reply_ids)
            and set(call_ids) == set(reply_ids)
        ):
            by_id = {reply.tool_call_id: reply for reply in replies}
            normalized.extend(by_id[call_id] for call_id in call_ids)
        else:
            normalized.extend(replies)
    return normalized


def _checkpoint_values_match(expected: dict, actual: dict) -> bool:
    """完整比较状态，仅容许独立工具回复的合法排列差异。"""
    if expected == actual:
        return True
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        return False
    if expected.keys() != actual.keys():
        return False
    if any(expected[key] != actual[key] for key in expected if key != "messages"):
        return False
    left = expected.get("messages")
    right = actual.get("messages")
    return (
        isinstance(left, list)
        and isinstance(right, list)
        and _normalize_parallel_tool_messages(left)
        == _normalize_parallel_tool_messages(right)
    )

@dataclass(frozen=True)
class PausedAgentExecution:
    """Agent 已经暂停并完成物理状态持久化。"""

    thread_id: str

    checkpoint_id: str

    checkpoint_ns: str

    interrupt_id: str

    payload: ApprovalInterruptPayload
    user_text: str = field(repr=False)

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
    管理每个会话最后一次通过安全审查的 Checkpoint。

    支持：
        1. MySQL 持久化存储。
        2. 单元测试内存存储。

    只有可信业务层才能提交安全状态。
    """

    def __init__(
            self,
            repository: SafeCheckpointRepository | None = None,
    ):
        """
        初始化安全状态注册表。

        提供 repository：
            使用 MySQL 持久化存储。

        未提供 repository：
            使用进程内存存储，供单元测试使用。
        """

        # 注入数据库访问层
        self._repository = repository

        # 根据当前存储模式选择待澄清状态存储实现
        self.clarifications = (
            repository.clarifications
            if repository is not None
            else ClarificationStore()
        )

        # 内存存储模式使用的字典
        self._checkpoints: dict[
            str,
            SafeCheckpoint,
        ] = {}

        # 保护内存状态读写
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

        # MySQL 持久化模式
        if self._repository is not None:
            record = SafeCheckpointRecord(
                thread_id=checkpoint.thread_id,

                checkpoint_id=checkpoint.checkpoint_id,

                checkpoint_ns=checkpoint.checkpoint_ns,
            )

            # 保存安全指针与清除待澄清状态
            self._repository.save(record)

            return checkpoint

        # 内存模式，供单元测试使用
        with self._lock:

            self.clarifications.remove(thread_id)

            self._checkpoints[
                thread_id
            ] = checkpoint

        return checkpoint

    # 4. 获取最后一次安全提交的状态
    def get(
            self,
            thread_id: str,
    ) -> SafeCheckpoint | None:
        """
        读取当前会话最后一次安全提交的 Checkpoint。
        """

        # 校验并标准化会话标识
        thread_id = self._normalize_thread_id(
            thread_id
        )

        # MySQL 持久化模式
        if self._repository is not None:

            record = self._repository.get(
                thread_id
            )

            # 当前会话尚未提交安全状态
            if record is None:
                return None

            # 将数据库记录转换为业务对象
            return SafeCheckpoint(
                thread_id=record.thread_id,

                checkpoint_id=record.checkpoint_id,

                checkpoint_ns=record.checkpoint_ns,
            )

        # 内存模式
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

        不删除 LangGraph 实际保存的 Checkpoint。
        """

        thread_id = self._normalize_thread_id(
            thread_id
        )

        # MySQL 持久化模式
        if self._repository is not None:
            # Repository 同时清理两种状态
            self._repository.remove(
                thread_id
            )

            return

        # 内存模式
        with self._lock:

            self.clarifications.remove(
                thread_id
            )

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
        # 数据库中存在物理 Checkpoint，
        # 但没有对应的安全状态指针。
        #
        # 暂时禁止继续执行，
        # 避免误删除历史状态，
        # 也避免恢复未经安全确认的状态。

        raise RuntimeError(
            "会话存在 Checkpoint，"
            "但缺少可信安全状态指针"
        )

    # 新会话或清理后的会话
    # 可以使用普通 thread_id 开始执行
    return config


def read_paused_checkpoint(
    agent,
    *,
    thread_id: str,
    checkpoint_id: str,
    checkpoint_ns: str,
    interrupt_id: str,
) -> PausedAgentExecution:
    """
    读取指定的待审批物理 Checkpoint。

    不允许回退到最新 Checkpoint。
    """

    # 1. 当前阶段只支持根 Agent 的审批
    if checkpoint_ns != "":
        raise RuntimeError(
            "暂不支持子图人工审批"
        )

    if not checkpoint_id or not interrupt_id:
        raise RuntimeError(
            "待审批 Checkpoint 标识不完整"
        )

    # 2. 使用明确的 Checkpoint 标识
    config = {
        "configurable": {
            "thread_id": thread_id,
            "checkpoint_id": checkpoint_id,
            "checkpoint_ns": checkpoint_ns,
        }
    }

    # 3. 从实际 Checkpointer 读取状态
    snapshot = agent.get_state(config)

    actual = snapshot.config.get(
        "configurable",
        {},
    )

    # 4. 验证物理快照身份
    if (
        actual.get("thread_id") != thread_id
        or actual.get("checkpoint_id") != checkpoint_id
        or actual.get("checkpoint_ns", "") != checkpoint_ns
    ):

        raise RuntimeError(
            "待审批 Checkpoint 身份不一致"
        )

    # 5. 必须是尚未执行完毕的状态
    if (
        not snapshot.values
        or not snapshot.next
        or len(snapshot.tasks) != 1
    ):

        raise RuntimeError(
            "待审批 Checkpoint 状态不合法"
        )

    task = snapshot.tasks[0]

    if task.error is not None:

        raise RuntimeError(
            "待审批任务存在执行异常"
        )

    # 6. 必须存在一个真实中断
    if len(task.interrupts) != 1:

        raise RuntimeError(
            "待审批任务中断数量不合法"
        )

    saved_interrupt = task.interrupts[0]

    if (
        saved_interrupt.id != interrupt_id
        or not isinstance(saved_interrupt.value, dict)
    ):

        raise RuntimeError(
            "待审批中断身份不一致"
        )

    # 7. 验证中断类型
    if (
        saved_interrupt.value.get("kind")
        != "MEMORY_CHANGE_APPROVAL"
    ):

        raise RuntimeError(
            "不支持的人工审批类型"
        )

    payload = ApprovalInterruptPayload.model_validate(
        saved_interrupt.value
    )

    # 8. 检查原始工具调用
    messages = snapshot.values.get(
        "messages",
        [],
    )

    if not messages:

        raise RuntimeError(
            "待审批状态缺少原始工具消息"
        )

    last_message = messages[-1]

    if (
        not isinstance(last_message, AIMessage)
        or len(last_message.tool_calls) != 1
        or last_message.tool_calls[0]["id"]
        != payload.tool_call_id
        or last_message.tool_calls[0]["name"]
        != "propose_memory_change"
    ):

        raise RuntimeError(
            "待审批工具调用不一致"
        )

    user_text = next(
        (message.content for message in reversed(messages)
         if isinstance(message, HumanMessage) and isinstance(message.content, str) and message.content.strip()),
        None,
    )
    if user_text is None or payload.evidence not in user_text:
        raise RuntimeError("待审批状态缺少原始用户输入")

    # 9. 返回已验证的暂停状态
    return PausedAgentExecution(
        thread_id=thread_id,
        checkpoint_id=checkpoint_id,
        checkpoint_ns=checkpoint_ns,
        interrupt_id=interrupt_id,
        payload=payload,
        user_text=user_text,
    )


def find_unregistered_approval(
    agent, *, thread_id: str, base_config: dict,
) -> PausedAgentExecution | None:
    """Use the physical head only to locate a single, provable approval interruption."""
    if getattr(agent, "checkpointer", None) is None:
        return None

    snapshot = agent.get_state(build_thread_config(thread_id))
    interruptions = [item for task in snapshot.tasks for item in task.interrupts]
    if not interruptions:
        return None
    if len(interruptions) != 1:
        raise RuntimeError("无法确认唯一的审批中断")

    head = snapshot.config["configurable"]
    paused = read_paused_checkpoint(
        agent, thread_id=thread_id, checkpoint_id=head["checkpoint_id"],
        checkpoint_ns=head.get("checkpoint_ns", ""), interrupt_id=interruptions[0].id,
    )
    base_id = base_config["configurable"].get("checkpoint_id")
    seen = set()
    input_count = 0

    # 跟随精确的父快照，不使用按时间排序的历史来推断分支。
    for _ in range(128):
        locator = snapshot.config["configurable"]
        current_id = locator.get("checkpoint_id")
        if (not current_id or current_id in seen or locator.get("thread_id") != thread_id
                or locator.get("checkpoint_ns", "") != ""):
            break
        if current_id == base_id:
            if input_count == 1 and snapshot.values and not snapshot.tasks and not snapshot.next:
                return paused
            break
        seen.add(current_id)
        if (snapshot.metadata or {}).get("source") == "input":
            input_count += 1
        if snapshot.parent_config is None:
            if base_id is None and input_count == 1:
                return paused
            break
        parent = snapshot.parent_config["configurable"]
        if not parent.get("checkpoint_id") or parent.get("thread_id") != thread_id:
            break
        snapshot = agent.get_state(snapshot.parent_config)
        if snapshot.config.get("configurable", {}).get("checkpoint_id") != parent["checkpoint_id"]:
            break

    raise RuntimeError("审批中断无法追溯到当前安全执行起点")


# 11. 提交已经确认安全的执行状态
def invoke_checkpointed_agent(
    agent,
    state: dict | Command,
    *,
    config: dict,
    context=None,
    allow_interrupt: bool = False,
) -> tuple[dict, dict] | PausedAgentExecution:
    """
    执行 Agent 并获取本次执行结果。

    正常完成：
        返回 result, checkpoint。

    人工审批暂停：
        返回 PausedAgentExecution。
    """

    # 1. 保留原有执行事件
    stream_modes = [
        "values",
        "checkpoints",
    ]

    # 仅人工审批模式额外读取中断事件
    if allow_interrupt:
        stream_modes.append("updates")

    invoke_kwargs = {
        "config": config,
        "stream_mode": stream_modes,
    }

    # 2. 注入请求级上下文
    if context is not None:

        invoke_kwargs["context"] = context

    # 3. 执行 Agent
    events = agent.invoke(
        state,
        **invoke_kwargs,
    )

    result = None

    checkpoint = None

    interrupts: dict[str, Interrupt] = {}

    # 4. 收集本轮执行事件
    for mode, value in events:

        # 捕获 LangGraph 中断信息
        if (
            mode in {"values", "updates"}
            and isinstance(value, dict)
            and "__interrupt__" in value
        ):

            items = value["__interrupt__"]

            if not isinstance(items, (list, tuple)):

                raise RuntimeError(
                    "Agent 中断事件格式不合法"
                )

            for item in items:

                if (
                    not isinstance(item, Interrupt)
                    or not item.id
                ):

                    raise RuntimeError(
                        "Agent 中断对象不合法"
                    )

                previous = interrupts.get(item.id)

                if (
                    previous is not None
                    and previous.value != item.value
                ):

                    raise RuntimeError(
                        "重复中断事件内容不一致"
                    )

                interrupts[item.id] = item

            # 中断字段不参与普通 Agent 状态比较
            value = {
                key: item
                for key, item in value.items()
                if key != "__interrupt__"
            }

        if mode == "values":

            result = value

        elif mode == "checkpoints":

            checkpoint = value

    # 5. 校验本次 Checkpoint 事件
    if not isinstance(checkpoint, dict):

        raise RuntimeError(
            "未获得本次执行的 Checkpoint"
        )

    initial = config["configurable"]

    completed = checkpoint["config"]["configurable"]

    if (
        completed.get("thread_id") != initial["thread_id"]
        or completed.get("checkpoint_ns", "")
        != initial.get("checkpoint_ns", "")
        or not completed.get("checkpoint_id")
        or completed["checkpoint_id"]
        == initial.get("checkpoint_id")
    ):

        raise RuntimeError(
            "Checkpoint 不属于本次会话执行"
        )

    # 6. 人工审批暂停分支
    if interrupts:

        if not allow_interrupt:

            raise RuntimeError(
                "当前执行不允许人工审批中断"
            )

        if len(interrupts) != 1:

            raise RuntimeError(
                "本轮仅允许一个人工审批中断"
            )

        event = next(iter(interrupts.values()))

        # 从数据库重新读取实际暂停状态
        paused = read_paused_checkpoint(
            agent,
            thread_id=initial["thread_id"],
            checkpoint_id=completed["checkpoint_id"],
            checkpoint_ns=completed.get(
                "checkpoint_ns",
                "",
            ),
            interrupt_id=event.id,
        )

        # 中断事件与持久化内容必须一致
        event_payload = ApprovalInterruptPayload.model_validate(
            event.value
        )

        if event_payload != paused.payload:

            raise RuntimeError(
                "中断事件与持久化审批内容不一致"
            )

        return paused

    # 7. 原有正常执行完成校验
    if (
        not isinstance(result, dict)
        or checkpoint.get("next")
        or checkpoint.get("tasks")
        or not checkpoint.get("values")
    ):

        raise RuntimeError(
            "未获得本次完整执行的 Checkpoint"
        )

    if any(
        checkpoint["values"].get(key) != value
        for key, value in result.items()
    ):

        raise RuntimeError(
            "Checkpoint 与执行结果不一致"
        )

    # 8. 正常执行结果
    return result, checkpoint


def validate_completed_checkpoint(
    agent,
    thread_id: str,
    *,
    checkpoint: dict,
) -> SafeCheckpointRecord:
    """
    提交 Agent 本轮已经完成的状态。

    调用条件：

    1. Agent 执行成功。
    2. 安全中间件已经通过。
    3. Runtime 已获取有效回复。
    4. 当前会话执行锁仍然被持有。
    """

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
    ):

        logger.warning(
            "Checkpoint 持久化快照校验失败：thread=%s has_values=%s has_next=%s has_tasks=%s",
            thread_id[:8], bool(snapshot.values), bool(snapshot.next), bool(snapshot.tasks),
        )
        raise RuntimeError(
            "Agent 状态尚未完整执行或与本次执行不符"
        )
    if not _checkpoint_values_match(checkpoint["values"], snapshot.values):
        logger.warning(
            "Checkpoint 持久化快照校验失败：thread=%s snapshot_values_match=False",
            thread_id[:8],
        )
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
    return SafeCheckpointRecord(
        thread_id=thread_id,
        checkpoint_id=checkpoint_id,
        checkpoint_ns=configurable.get(
            "checkpoint_ns",
            "",
        ),
    )


def commit_agent_checkpoint(
    agent,
    thread_id: str,
    *,
    checkpoint: dict,
    registry: SafeCheckpointRegistry | None = None,
) -> SafeCheckpoint:

    if registry is None:
        registry = safe_checkpoint_registry

    record = validate_completed_checkpoint(
        agent,
        thread_id,
        checkpoint=checkpoint,
    )

    return registry.commit(
        thread_id=record.thread_id,
        checkpoint_id=record.checkpoint_id,
        checkpoint_ns=record.checkpoint_ns,
    )
