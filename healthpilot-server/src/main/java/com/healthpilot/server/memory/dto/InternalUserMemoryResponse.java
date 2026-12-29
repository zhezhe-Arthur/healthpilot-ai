package com.healthpilot.server.memory.dto;

import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;

import java.time.LocalDate;

/**
 * 面向 Python Agent 的长期记忆内部响应。
 */
public record InternalUserMemoryResponse(

        String id,

        MemoryCategory category,

        String memoryKey,

        String content,

        MemorySource source,

        LocalDate observedDate,

        Long version

) {

    public static InternalUserMemoryResponse from(
            UserMemoryResponse response
    ) {

        return new InternalUserMemoryResponse(

                response.id(),

                response.category(),

                response.memoryKey(),

                response.content(),

                response.source(),

                response.observedDate(),

                response.version()
        );
    }
}