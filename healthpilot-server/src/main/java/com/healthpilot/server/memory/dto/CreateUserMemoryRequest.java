package com.healthpilot.server.memory.dto;

import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;

import jakarta.validation.constraints.*;

import java.time.LocalDate;

/**
 * 创建长期记忆请求。
 */
public record CreateUserMemoryRequest(

        @NotNull(message = "记忆分类不能为空")
        MemoryCategory category,

        @NotBlank(message = "记忆标识不能为空")
        @Size(max = 128)
        @Pattern(
                regexp = "^[a-z0-9]+(?:[._-][a-z0-9]+)*$",
                message = "记忆标识格式不合法"
        )
        String memoryKey,

        @NotBlank(message = "记忆内容不能为空")
        @Size(max = 1000)
        String content,

        @NotNull(message = "信息来源不能为空")
        MemorySource source,

        LocalDate observedDate

) {
}