package com.healthpilot.server.memory.dto;

import com.healthpilot.server.memory.entity.UserMemoryEntity;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;
import com.healthpilot.server.memory.enums.MemoryStatus;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;

/**
 * 用户长期记忆响应对象。
 */
public record UserMemoryResponse(

        String id,

        MemoryCategory category,

        String memoryKey,

        String content,

        MemorySource source,

        LocalDate observedDate,

        MemoryStatus status,

        String confirmedAt,

        Long version,

        String createdAt,

        String updatedAt

) {

    public static UserMemoryResponse from(
            UserMemoryEntity entity
    ) {

        return new UserMemoryResponse(

                entity.getId().toString(),

                entity.getCategory(),

                entity.getMemoryKey(),

                entity.getContent(),

                entity.getSource(),

                entity.getObservedDate(),

                entity.getStatus(),

                utc(entity.getConfirmedAt()),

                entity.getVersion(),

                utc(entity.getCreatedAt()),

                utc(entity.getUpdatedAt())
        );
    }

    private static String utc(LocalDateTime value) {

        return value == null
                ? null
                : value.toInstant(ZoneOffset.UTC).toString();
    }
}