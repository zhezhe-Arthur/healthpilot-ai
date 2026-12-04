import logging

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
)

from app.memory.checkpointer import (
    build_thread_config,
)
from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
    safe_checkpoint_registry,
    get_session_lock,
)

# 创建日志对象
logger = logging.getLogger(__name__)


# 1. 历史上下文限制
# 最大历史消息数量
DEFAULT_MAX_MESSAGES = 6

# 单条消息最大字符数
DEFAULT_MAX_MESSAGE_CHARS = 1000

# 所有历史消息的最大文本字符数
DEFAULT_MAX_TOTAL_CHARS = 3000


# 2. 历史消息数据结构
class ContextMessage(BaseModel):
    """
    提供给意图识别模块的历史消息。

    注意：
    这是经过格式过滤的历史消息，
    不代表已经完成安全审查。
    """

    # 禁止未定义字段
    model_config = ConfigDict(
        extra="forbid"
    )
    # 只允许用户和助手两种角色
    role: Literal["user", "assistant"]
    # 文本消息内容
    content: str


# 3. 历史上下文返回结构
class ConversationContext(BaseModel):
    """历史上下文读取结果。"""

    model_config = ConfigDict(
        extra="forbid"
    )

    # 当前会话标识
    thread_id: str | None = None

    # 历史消息列表
    messages: list[ContextMessage] = Field(
        default_factory=list
    )

    # 是否读取成功
    loaded: bool = True

    # 是否因为长度限制而截断
    truncated: bool = False

    # 读取失败原因
    error: str | None = None



# 4. 消息格式转换
def _convert_message(
    message,
) -> ContextMessage | None:
    """
    将 LangChain 消息转换为上下文消息。

    只保留普通用户消息和普通 AI 回复。
    """

    # 判断是否为用户消息
    if isinstance(message, HumanMessage):

        role = "user"

    # 判断是否为 AI 消息
    elif isinstance(message, AIMessage):

        # 工具调用消息不参与意图识别
        if (
            message.tool_calls
            or message.invalid_tool_calls
        ):

            return None

        role = "assistant"

    else:

        # SystemMessage、ToolMessage 等
        # 不提供给当前意图识别模块
        return None

    # 暂时只支持普通字符串文本
    if not isinstance(
        message.content,
        str,
    ):

        return None

    # 去除首尾空格
    content = message.content.strip()

    # 忽略空消息
    if not content:

        return None

    # 转换为统一结构
    return ContextMessage(
        role=role,
        content=content,
    )


# 5. 提取最近的历史消息
def extract_recent_messages(
    messages: list,
    *,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
) -> tuple[list[ContextMessage], bool]:
    """
    从 Agent State 中提取最近历史消息。

    返回：

    1. 经过过滤和长度控制的历史消息
    2. 是否发生截断
    """

    # 校验限制参数
    if (
        max_messages <= 0
        or max_message_chars <= 0
        or max_total_chars <= 0
    ):

        raise ValueError(
            "上下文限制参数必须大于0"
        )

    # 保存最终选中的消息
    selected: list[ContextMessage] = []

    # 已使用的文本字符数量
    used_chars = 0

    # 标记是否发生截断
    truncated = False

    # 从最新消息开始读取
    for raw_message in reversed(messages):

        # 转换消息格式
        message = _convert_message(
            raw_message
        )

        # 忽略不支持的消息类型
        if message is None:

            continue

        # 已经达到消息数量上限
        if len(selected) >= max_messages:

            truncated = True

            break

        # 获取剩余文本长度
        remaining_chars = (
            max_total_chars - used_chars
        )

        # 总长度已经达到上限
        if remaining_chars <= 0:

            truncated = True

            break

        # 单条消息允许使用的字符数
        allowed_chars = min(
            max_message_chars,
            remaining_chars,
        )

        # 单条消息超过限制时进行截断
        if len(message.content) > allowed_chars:

            message = message.model_copy(
                update={
                    "content": message.content[
                        :allowed_chars
                    ]
                }
            )

            truncated = True

        # 保存当前消息
        selected.append(message)

        # 累加已使用的字符数
        used_chars += len(
            message.content
        )

    # 因为之前是倒序读取，
    # 所以返回前需要恢复时间正序
    selected.reverse()

    return selected, truncated


# 6. 读取 Checkpointer 历史上下文
def load_conversation_context(
    thread_id: str | None,
    *,
    agent=None,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
) -> ConversationContext:
    """
    根据 thread_id 读取历史会话状态。

    不执行 Agent。
    不调用 LLM。
    不修改 Checkpoint。

    调用前应由可信业务层验证会话归属。

    返回的历史消息尚未经过本次安全审查，
    不应直接作为可信指令使用。
    """

    # 新会话没有历史上下文
    if thread_id is None:

        return ConversationContext()

    try:

        # 验证并构造会话配置
        config = build_thread_config(
            thread_id
        )

        # 获取标准化后的会话标识
        thread_id = config[
            "configurable"
        ]["thread_id"]

        # 如果没有传入测试 Agent，
        # 则使用实际 Health Agent
        if agent is None:

            from app.agent.health_agent import (
                health_agent,
            )

            agent = health_agent

        # 读取当前会话状态快照
        snapshot = agent.get_state(
            config
        )

        # 获取已经保存的消息列表
        raw_messages = snapshot.values.get(
            "messages",
            [],
        )

        # 提取最近的有效历史消息
        messages, truncated = (
            extract_recent_messages(
                raw_messages,
                max_messages=max_messages,
                max_message_chars=max_message_chars,
                max_total_chars=max_total_chars,
            )
        )

        # 日志只记录统计信息，
        # 不记录具体健康对话内容
        logger.info(
            "历史上下文读取完成："
            "messages=%s, truncated=%s",
            len(messages),
            truncated,
        )

        # 返回结构化上下文
        return ConversationContext(
            thread_id=thread_id,
            messages=messages,
            loaded=True,
            truncated=truncated,
        )

    except ValueError:

        # 参数无效与没有历史记录不同
        return ConversationContext(
            thread_id=(
                thread_id
                if isinstance(thread_id, str)
                else None
            ),
            loaded=False,
            error="会话标识或上下文参数无效",
        )

    except Exception as exc:

        # 不记录可能包含健康信息的异常正文
        logger.warning(
            "历史上下文读取失败：%s",
            type(exc).__name__,
        )

        return ConversationContext(
            thread_id=thread_id,
            loaded=False,
            error="历史上下文读取失败",
        )

def limit_context_messages(messages: list[ContextMessage]) -> list[ContextMessage]:
    """合并澄清问答时沿用普通消息的数量与长度上限。"""
    raw = [
        (HumanMessage if message.role == "user" else AIMessage)(content=message.content)
        for message in messages
    ]
    return extract_recent_messages(raw)[0]


# 7. 读取已经提交的安全历史上下文
def load_safe_conversation_context(
    thread_id: str | None,
    *,
    agent=None,
    registry: SafeCheckpointRegistry | None = None,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
) -> ConversationContext:
    """
    只读取最后一个已确认的安全 Checkpoint。

    不允许回退到未经确认的最新状态。

    不执行 Agent。
    不调用 LLM。
    不修改 Checkpoint。
    """

    if registry is None:

        registry = safe_checkpoint_registry

    # 新会话没有历史
    if thread_id is None:

        return ConversationContext()

    try:

        # 验证并标准化会话标识
        config = build_thread_config(
            thread_id
        )

        thread_id = config[
            "configurable"
        ]["thread_id"]

        # 获取会话锁
        with get_session_lock(thread_id):

            # 获取安全历史配置
            safe_config = registry.build_safe_config(
                thread_id
            )

            # 没有安全状态：返回空历史
            if safe_config is None:

                return ConversationContext(

                    thread_id=thread_id,

                    messages=[],

                    loaded=True,
                )

            # 获取实际 Health Agent
            if agent is None:

                from app.agent.health_agent import (
                    health_agent,
                )

                agent = health_agent

            # 读取指定安全 Checkpoint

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

            # 安全指针不存在或状态不完整
            if (
                actual_id != expected_id
                or not snapshot.values
                or snapshot.next
                or snapshot.tasks
            ):

                raise RuntimeError(
                    "安全历史状态不可用"
                )

            # 获取历史消息
            raw_messages = snapshot.values.get(
                "messages",
                [],
            )

            # 复用已有消息过滤与长度限制
            messages, truncated = (
                extract_recent_messages(

                    raw_messages,

                    max_messages=max_messages,

                    max_message_chars=max_message_chars,

                    max_total_chars=max_total_chars,
                )
            )

            return ConversationContext(

                thread_id=thread_id,

                messages=messages,

                loaded=True,

                truncated=truncated,
            )

    except Exception as exc:

        logger.warning(
            "安全历史上下文读取失败：%s",
            type(exc).__name__,
        )

        return ConversationContext(

            thread_id=(
                thread_id
                if isinstance(thread_id, str)
                else None
            ),

            loaded=False,

            error="安全历史上下文读取失败",
        )
