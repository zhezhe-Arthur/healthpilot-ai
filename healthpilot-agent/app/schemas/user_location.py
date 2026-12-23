import hashlib

from zoneinfo import (
    ZoneInfo,
    ZoneInfoNotFoundError,
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from pydantic.alias_generators import to_camel

from app.schemas.environment import LocationInfo


# 1. Java内部所在地数据结构
class UserLocationData(BaseModel):

    model_config = ConfigDict(

        # Python snake_case与Java camelCase转换
        alias_generator=to_camel,

        populate_by_name=True,

        # 拒绝未定义的字段
        extra="forbid",

        strict=True,

        allow_inf_nan=False,

        str_strip_whitespace=True,

        # 避免校验异常直接显示敏感输入
        hide_input_in_errors=True,
    )

    # 稳定地理区域编码
    region_key: str = Field(
        min_length=1,
        max_length=128,
    )

    # 区域名称
    name: str = Field(
        min_length=1,
        max_length=512,
    )

    # 国家名称
    country: str = Field(
        min_length=1,
        max_length=512,
    )

    # 国家编码
    country_code: str = Field(
        pattern=r"^[A-Z]{2}$",
    )

    # 省级区域
    province: str | None = Field(
        default=None,
        max_length=512,
    )

    # 上级城市
    administrative_area: str | None = Field(
        default=None,
        max_length=512,
    )

    # 纬度
    latitude: float = Field(
        ge=-90,
        le=90,
    )

    # 经度
    longitude: float = Field(
        ge=-180,
        le=180,
    )

    # IANA 时区
    timezone: str = Field(
        min_length=1,
        max_length=128,
    )

    # 校验时区
    @field_validator("timezone")
    @classmethod
    def validate_timezone(
        cls,
        value: str,
    ) -> str:

        try:

            ZoneInfo(value)

        except (
            ZoneInfoNotFoundError,
            ValueError,
        ):

            raise ValueError(
                "所在地时区不合法"
            ) from None

        return value

    # 转换成环境模块标准LocationInfo
    def to_location_info(
        self,
    ) -> LocationInfo:

        # 使用稳定区域编码生成64位环境标识
        location_id = hashlib.sha256(
            f"geo:{self.region_key}".encode(
                "utf-8"
            )
        ).hexdigest()

        return LocationInfo(

            location_id=location_id,

            name=self.name,

            country=self.country,

            country_code=self.country_code,

            province=self.province,

            administrative_area=(
                self.administrative_area
            ),

            latitude=self.latitude,

            longitude=self.longitude,

            timezone=self.timezone,
        )


# 2. Java用户所在地响应
class UserLocationResponse(BaseModel):

    model_config = ConfigDict(

        extra="forbid",

        strict=True,

        hide_input_in_errors=True,
    )

    # 用户是否设置过所在地
    configured: bool

    # 当前所在地是否有效
    available: bool

    # 所在地数据
    location: UserLocationData | None = None

    # 校验状态一致性
    @model_validator(mode="after")
    def validate_location_status(self):

        if self.available:

            if not self.configured:

                raise ValueError(
                    "所在地配置状态不一致"
                )

            if self.location is None:

                raise ValueError(
                    "有效所在地缺少区域数据"
                )

            # 确保能够转换成标准环境位置
            self.location.to_location_info()

        elif self.location is not None:

            raise ValueError(
                "无效所在地不能包含区域数据"
            )

        return self

    # 获取环境模块所需所在地
    def to_location_info(
        self,
    ) -> LocationInfo | None:

        if not self.available:

            return None

        if self.location is None:

            return None

        return self.location.to_location_info()
