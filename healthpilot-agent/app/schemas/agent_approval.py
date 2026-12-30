from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.schemas.chat import ChatResponse

from app.schemas.user_memory import (
    MemoryCategory,
    MEMORY_KEY_PATTERN,
)


# 1. 公共常量
MAX_BIGINT = 9223372036854775807


# 2. UUID4 标识校验
def validate_uuid4(value: str) -> str:

    result = UUID(value)

    if (
        result.version != 4
        or str(result) != value
    ):

        raise ValueError(
            "标识必须为标准UUID4"
        )

    return value


UUID4Text = Annotated[
    str,
    Field(min_length=36, max_length=36),
    AfterValidator(validate_uuid4),
]


# 3. 数据库ID校验
def validate_database_id(value: str) -> str:

    if int(value) > MAX_BIGINT:

        raise ValueError(
            "数据库ID超出范围"
        )

    return value


DatabaseId = Annotated[
    str,
    Field(pattern=r"^[1-9][0-9]{0,18}$"),
    AfterValidator(validate_database_id),
]


# 4. 业务版本
BusinessVersion = Annotated[
    int,
    Field(ge=0, le=MAX_BIGINT),
]


# 5. 审批终态
DecisionTerminalStatus = Literal[
    "APPROVED",
    "REJECTED",
    "EXPIRED",
    "STALE",
]


# 6. 跨服务基础Schema
class ApprovalSchema(BaseModel):

    model_config = ConfigDict(

        alias_generator=to_camel,

        populate_by_name=True,

        extra="forbid",

        strict=True,

        frozen=True,

        hide_input_in_errors=True,
    )


# ==========================================
# 第一部分：审批提案
# ==========================================

# 7. 待确认的长期记忆内容
class MemoryChangeData(ApprovalSchema):

    category: MemoryCategory

    memory_key: str = Field(
        min_length=1,
        max_length=128,
        pattern=MEMORY_KEY_PATTERN,
    )

    content: str = Field(
        min_length=1,
        max_length=1000,
    )

    # Agent只能根据用户明确陈述发起申请
    source: Literal["USER_STATEMENT"]

    observed_date: str | None = None

    @field_validator("content")
    @classmethod
    def validate_content(
        cls,
        value: str,
    ) -> str:

        if not value.strip():

            raise ValueError(
                "记忆内容不能为空"
            )

        # 与Java String长度限制保持一致
        if len(value.encode("utf-16-le")) // 2 > 1000:

            raise ValueError(
                "记忆内容过长"
            )

        return value

    @field_validator("observed_date")
    @classmethod
    def validate_observed_date(
        cls,
        value: str | None,
    ) -> str | None:

        if value is None:

            return None

        parsed = date.fromisoformat(value)

        if parsed.isoformat() != value:

            raise ValueError(
                "记忆日期格式不合法"
            )

        return value


# 8. 长期记忆变更提案
class MemoryChangeProposal(ApprovalSchema):

    memory: MemoryChangeData

    # 新增记忆时两个字段均为空
    # 修改记忆时两个字段均必须存在
    target_id: DatabaseId | None = None

    target_version: BusinessVersion | None = None

    @model_validator(mode="after")
    def validate_target(self):

        if (
            (self.target_id is None)
            != (self.target_version is None)
        ):

            raise ValueError(
                "记忆目标ID与版本必须同时存在"
            )

        return self


# 9. Agent审批提案
class AgentApprovalRequest(ApprovalSchema):

    # 由可信Runtime生成
    proposal_id: UUID4Text

    decision_type: Literal["MEMORY_CHANGE"]

    memory_change: MemoryChangeProposal


# ==========================================
# 第二部分：审批结果
# ==========================================

# 10. 已执行的记忆业务结果引用
class MemoryResultReference(ApprovalSchema):

    resource_type: Literal["USER_MEMORY"]

    memory_id: DatabaseId

    status: Literal["ACTIVE"]

    version: BusinessVersion


# 11. Java发送的Agent恢复请求
class AgentResumeRequest(ApprovalSchema):

    thread_id: UUID4Text

    proposal_id: UUID4Text

    decision_id: DatabaseId

    decision_version: BusinessVersion

    decision_type: Literal["MEMORY_CHANGE"]

    status: DecisionTerminalStatus

    result_reference: MemoryResultReference | None

    # 正式业务决策结束时间
    resolved_at: str = Field(
        pattern=(
            r"^\d{4}-\d{2}-\d{2}"
            r"T\d{2}:\d{2}:\d{2}"
            r"(?:\.\d{1,6})?Z$"
        )
    )

    @field_validator("resolved_at")
    @classmethod
    def validate_resolved_at(
        cls,
        value: str,
    ) -> str:

        datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        return value

    @model_validator(mode="after")
    def validate_result(self):

        if (
            self.status == "APPROVED"
            and self.result_reference is None
        ):

            raise ValueError(
                "审批通过必须包含业务执行结果"
            )

        if (
            self.status != "APPROVED"
            and self.result_reference is not None
        ):

            raise ValueError(
                "未通过审批不能包含业务执行结果"
            )

        return self

    # 转换为20.2 Repository使用的结果格式
    def to_decision_result(self) -> dict:

        return {

            "status": self.status,

            "resultReference": (

                self.result_reference.model_dump(
                    mode="json",
                    by_alias=True,
                )

                if self.result_reference is not None

                else None
            ),
        }


# ==========================================
# 第三部分：Agent响应
# ==========================================

# 12. Agent暂停响应
class WaitingApprovalResponse(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )

    status: Literal["WAITING_APPROVAL"] = (
        "WAITING_APPROVAL"
    )

    thread_id: UUID4Text

    intent: Literal["HEALTH_CHAT"] = "HEALTH_CHAT"

    # 暂停状态不能暴露普通业务结果
    data: None = None

    messages: list[str] = Field(
        default_factory=list
    )

    memory_candidates: list[dict] = Field(
        default_factory=list,
        max_length=0,
    )

    adjustment_target: None = None

    # 唯一允许返回的审批提案
    approval_request: AgentApprovalRequest


# 13. Agent恢复完成响应
class AgentResumeResponse(ApprovalSchema):

    proposal_id: UUID4Text

    decision_id: DatabaseId

    decision_version: BusinessVersion

    response: ChatResponse

    @model_validator(mode="after")
    def validate_response(self):

        if (
            self.response.status != "READY"
            or self.response.intent != "HEALTH_CHAT"
            or self.response.thread_id is None
            or not isinstance(self.response.data, str)
            or not self.response.data.strip()
            or self.response.memory_candidates
            or self.response.adjustment_target is not None
        ):

            raise ValueError(
                "Agent尚未产生有效恢复响应"
            )

        validate_uuid4(
            self.response.thread_id
        )

        return self


# 14. Java确认接收恢复结果
class AgentResumeAckRequest(ApprovalSchema):

    thread_id: UUID4Text

    proposal_id: UUID4Text

    decision_id: DatabaseId

    decision_version: BusinessVersion

# LangGraph 内部审批中断数据
class ApprovalInterruptPayload(ApprovalSchema):

    kind: Literal["MEMORY_CHANGE_APPROVAL"] = (
        "MEMORY_CHANGE_APPROVAL"
    )

    # 需要提交给 Java 的审批申请
    approval_request: AgentApprovalRequest

    # 原始工具调用标识
    tool_call_id: str = Field(
        min_length=1,
        max_length=256,
    )

    # 用户原始陈述中的证据
    evidence: str = Field(
        min_length=1,
        max_length=1000,
    )