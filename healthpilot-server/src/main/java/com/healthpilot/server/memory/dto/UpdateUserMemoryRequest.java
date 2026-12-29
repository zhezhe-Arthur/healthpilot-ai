package com.healthpilot.server.memory.dto;

import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;

import jakarta.validation.constraints.*;

import java.time.LocalDate;

/**
 * 更新长期记忆请求。
 */
public record UpdateUserMemoryRequest(

        @NotNull(message = "版本号不能为空")
        @PositiveOrZero
        Long version,

        @NotNull(message = "记忆分类不能为空")
        MemoryCategory category,

        @NotBlank(message = "记忆内容不能为空")
        @Size(max = 1000)
        String content,

        @NotNull(message = "信息来源不能为空")
        MemorySource source,

        LocalDate observedDate

) {
}