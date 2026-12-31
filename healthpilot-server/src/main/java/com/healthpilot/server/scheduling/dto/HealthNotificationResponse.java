package com.healthpilot.server.scheduling.dto;

import com.healthpilot.server.scheduling.entity.HealthNotificationEntity;
import com.healthpilot.server.scheduling.enums.HealthNotificationType;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;

public record HealthNotificationResponse(

        String id,

        String scheduleId,

        HealthNotificationType notificationType,

        String title,

        String content,

        boolean read,

        Instant readAt,

        Instant createdAt

) {

    public static HealthNotificationResponse from(
            HealthNotificationEntity entity
    ) {

        return new HealthNotificationResponse(

                entity.getId().toString(),

                entity.getScheduleId().toString(),

                entity.getNotificationType(),

                entity.getTitle(),

                entity.getContent(),

                entity.isRead(),

                toInstant(entity.getReadAt()),

                toInstant(entity.getCreatedAt())
        );
    }


    private static Instant toInstant(LocalDateTime value) {

        return value == null
                ? null
                : value.toInstant(ZoneOffset.UTC);
    }
}