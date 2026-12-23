package com.healthpilot.server.location.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

/**
 * 用户所在地确认请求。
 */
public record UserLocationRequest(

        @NotBlank(message = "国家编码不能为空")
        @Pattern(
                regexp = "^[A-Z]{2}$",
                message = "国家编码格式不合法"
        )
        String countryCode,

        @Size(
                max = 100,
                message = "省份名称不能超过100个字符"
        )
        String province,

        @NotBlank(message = "城市名称不能为空")
        @Size(
                max = 100,
                message = "城市名称不能超过100个字符"
        )
        String city,

        @Size(
                max = 100,
                message = "区县名称不能超过100个字符"
        )
        String district,

        @PositiveOrZero(message = "版本号不合法")
        Long version

) {
}