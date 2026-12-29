from datetime import date
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel


# 1. 长期记忆分类
MemoryCategory = Literal[
    "LIFESTYLE",
    "PREFERENCE",
    "HEALTH_CONSTRAINT",
    "SCHEDULE",
    "OTHER",
]


# 2. 信息来源
MemorySource = Literal[
    "USER_STATEMENT",
    "MEDICAL_DOCUMENT",
    "WEEKLY_FEEDBACK",
    "AI_INFERENCE",
]


MEMORY_KEY_PATTERN = (
    r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$"
)


# 3. 单条已确认的长期记忆
class InternalUserMemoryResponse(BaseModel):

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )

    id: str = Field(
        pattern=r"^[1-9][0-9]{0,18}$",
    )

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

    source: MemorySource

    observed_date: date | None = None

    version: int = Field(
        ge=0,
        le=9223372036854775807,
    )

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:

        if not value.strip():
            raise ValueError("记忆内容不能为空")

        return value

    @field_validator("observed_date", mode="before")
    @classmethod
    def validate_observed_date(cls, value):

        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError("记忆日期格式不合法")

        result = date.fromisoformat(value)

        if result.isoformat() != value:
            raise ValueError("记忆日期格式不合法")

        return result


# 4. 分页响应
class InternalUserMemoryPageResponse(BaseModel):

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )

    memories: list[InternalUserMemoryResponse] = Field(
        max_length=8,
    )

    page: int = Field(
        ge=0,
        le=1000,
    )

    size: int = Field(
        ge=1,
        le=8,
    )

    has_next: bool

    @model_validator(mode="after")
    def validate_page(self):

        if len(self.memories) > self.size:
            raise ValueError("记忆数量超过分页限制")

        if self.has_next and len(self.memories) != self.size:
            raise ValueError("记忆分页状态不一致")

        keys = {
            item.memory_key
            for item in self.memories
        }

        ids = {
            item.id
            for item in self.memories
        }

        if (
            len(keys) != len(self.memories)
            or len(ids) != len(self.memories)
        ):
            raise ValueError("存在重复记忆记录")

        return self