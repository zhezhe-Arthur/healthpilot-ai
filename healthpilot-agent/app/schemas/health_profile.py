from datetime import datetime
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from pydantic.alias_generators import to_camel


# 1. 用户活动水平
class ActivityLevel(str, Enum):

    SEDENTARY = "SEDENTARY"

    LIGHT = "LIGHT"

    MODERATE = "MODERATE"

    ACTIVE = "ACTIVE"

    VERY_ACTIVE = "VERY_ACTIVE"



# 2. Java健康画像响应结构
class HealthProfileResponse(BaseModel):

    model_config = ConfigDict(

        # Python snake_case与Java camelCase转换
        alias_generator=to_camel,

        populate_by_name=True,

        # 拒绝未定义的字段
        extra="forbid",

        # 避免校验异常直接显示敏感输入
        hide_input_in_errors=True,

        revalidate_instances="always",
    )

    # 健康画像ID
    id: int = Field(
        gt=0,
        le=9223372036854775807,
        strict=True,
    )

    # 出生年份
    birth_year: int | None = Field(
        ge=1900,
        le=2100,
        strict=True,
    )

    # 身高
    height_cm: float | None = Field(
        ge=30,
        le=300,
        strict=True,
        allow_inf_nan=False,
    )

    # 活动水平
    activity_level: ActivityLevel | None

    # 作息描述
    sleep_schedule: str | None = Field(
        max_length=100,
    )

    # 健康备注
    health_notes: str | None = Field(
        max_length=1000,
    )

    # 时区
    timezone: str = Field(
        min_length=1,
        max_length=64,
    )

    # 数据版本
    version: int = Field(
        ge=0,
        le=9223372036854775807,
        strict=True,
    )

    # 创建时间
    created_at: datetime

    # 更新时间
    updated_at: datetime


    @field_validator("timezone")
    @classmethod
    def validate_timezone(
        cls,
        value: str,
    ) -> str:

        if not value.strip():

            raise ValueError(
                "健康画像时区不能为空"
            )

        return value


    @field_validator(
        "created_at",
        "updated_at",
        mode="before",
    )
    @classmethod
    def validate_datetime(
        cls,
        value,
    ) -> datetime:

        # 实例重新验证时字段已转为 datetime，仍然只允许无偏移的本地时间。
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                raise ValueError("健康画像时间不应包含时区偏移")
            return value

        # Java LocalDateTime应以ISO字符串传输
        if not isinstance(value, str) or "T" not in value:

            raise ValueError(
                "健康画像时间格式不合法"
            )

        try:

            result = datetime.fromisoformat(value)

        except ValueError:

            raise ValueError(
                "健康画像时间格式不合法"
            ) from None

        # Java LocalDateTime本身不包含时区
        if result.tzinfo is not None:

            raise ValueError(
                "健康画像时间不应包含时区偏移"
            )

        return result
