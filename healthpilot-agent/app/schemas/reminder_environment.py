from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReminderEnvironmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    region_key: str = Field(min_length=1, max_length=128)
    status: Literal["COMPLETE", "PARTIAL", "UNAVAILABLE"]
    weather_condition: str | None = Field(default=None, max_length=40)
    temperature_c: float | None = None
    humidity_percent: float | None = Field(default=None, ge=0, le=100)
    aqi: float | None = Field(default=None, ge=0)
    aqi_standard: str | None = Field(default=None, max_length=64)
    daylight_minutes: int | None = Field(default=None, ge=0, le=1440)
    alert_present: bool | None = None
