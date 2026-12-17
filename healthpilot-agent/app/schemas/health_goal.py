"""Java 内部健康目标查询的只读响应。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, field_validator, model_validator
from pydantic.alias_generators import to_camel


class HealthGoalResponse(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, extra="forbid", hide_input_in_errors=True,
        revalidate_instances="always",
    )

    id: int = Field(gt=0, le=2**63 - 1, strict=True)
    category: Literal["BODY", "MENTAL", "SLEEP", "DIET", "EXERCISE", "OTHER"]
    title: str = Field(min_length=1, max_length=120)
    description: str | None = Field(max_length=1000)
    target_value: Decimal | None = Field(ge=0, max_digits=10, decimal_places=2)
    target_unit: str | None = Field(min_length=1, max_length=20)
    target_date: date | None
    status: Literal["ACTIVE"]
    version: int = Field(ge=0, le=2**63 - 1, strict=True)
    created_at: NaiveDatetime
    updated_at: NaiveDatetime

    @field_validator("target_value", mode="before")
    @classmethod
    def numeric_value(cls, value):
        if value is not None and type(value) not in (float, int, Decimal):
            raise ValueError("目标数值必须是数字")
        return value

    @field_validator("target_date", mode="before")
    @classmethod
    def iso_date(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or len(value) != 10 or date.fromisoformat(value).isoformat() != value:
            raise ValueError("目标日期格式错误")
        return value

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def local_datetime(cls, value):
        if not isinstance(value, datetime) and not (isinstance(value, str) and "T" in value):
            raise ValueError("目标时间格式错误")
        return value

    @model_validator(mode="after")
    def check_fields(self):
        if not self.title.strip() or (self.target_unit is not None and not self.target_unit.strip()):
            raise ValueError("目标名称或单位为空")
        if (self.target_value is None) != (self.target_unit is None):
            raise ValueError("目标数值和单位必须同时提供")
        return self
