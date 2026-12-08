from typing import Literal, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from app.schemas.intent import IntentType


# 1. Chat API 请求结构
class ChatRequest(BaseModel):
    """
    Agent 对话接口请求。

    用于接收外部业务服务提交的用户消息。
    """

    # 禁止传入未定义的请求字段
    model_config = ConfigDict(
        extra="forbid"
    )

    # 用户当前输入的消息
    message: str = Field(

        # 最少一个字符
        min_length=1,

        # 与 Runtime 输入长度保持一致
        max_length=12000,

        description="用户当前输入的消息",
    )

    # 会话标识
    # None 表示创建新会话
    thread_id: str | None = Field(

        default=None,

        min_length=1,

        max_length=128,

        description="Agent 会话标识",
    )

    # 消息内容校验

    @field_validator("message", mode="before")
    @classmethod
    def validate_message(cls, value):

        # 对字符串去除首尾空白
        if isinstance(value, str):

            return value.strip()

        # 其他类型交给 Pydantic 验证
        return value

    # 会话标识校验
    @field_validator("thread_id", mode="before")
    @classmethod
    def validate_thread_id(cls, value):

        # None 表示创建新会话
        if value is None:

            return None

        # 去除会话标识首尾空白
        if isinstance(value, str):

            return value.strip()

        return value

# 2. Chat API 响应结构

class ChatResponse(BaseModel):
    """
    Agent 对话接口响应。

    将内部 RuntimeResult 转换为
    外部业务服务使用的响应协议。
    """

    model_config = ConfigDict(
        extra="forbid"
    )

    # 业务运行状态
    status: Literal[
        "READY",
        "REVIEW",
        "REJECT",
    ]

    # 当前会话标识
    thread_id: str | None = None

    # 用户本次请求的业务意图
    intent: IntentType | None = None

    # 业务返回数据
    # 可能是普通文本或结构化健康计划
    data: Any = None

    # 提示、警告或错误信息
    messages: list[str] = Field(
        default_factory=list
    )

    # 待确认的健康记忆候选
    memory_candidates: list[dict] = Field(
        default_factory=list
    )

    # 健康计划调整依据
    # 供可信 Java 业务服务后续复核
    adjustment_target: dict | None = None