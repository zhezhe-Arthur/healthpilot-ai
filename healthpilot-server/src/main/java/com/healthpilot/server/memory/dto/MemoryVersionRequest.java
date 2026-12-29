package com.healthpilot.server.memory.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.PositiveOrZero;

/**
 * 记忆状态变更版本请求。
 */
public record MemoryVersionRequest(

        @NotNull(message = "版本号不能为空")
        @PositiveOrZero
        Long version

) {
}