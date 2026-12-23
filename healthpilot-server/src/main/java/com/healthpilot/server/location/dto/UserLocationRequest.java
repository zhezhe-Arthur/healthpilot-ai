
package com.healthpilot.server.location.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

/**
 * 设置用户所在地请求。
 */
public record UserLocationRequest(

        @NotNull(message = "地理区域 ID 不能为空")
        @Positive(message = "地理区域 ID 必须大于 0")
        Long regionId

) {
}
