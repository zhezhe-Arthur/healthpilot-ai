package com.healthpilot.server.scheduling.dto;

import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;
import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;

import com.healthpilot.server.healthplan.entity.HealthPlanItemEntity;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneOffset;

import java.util.Objects;

public record HealthTaskScheduleResponse(

        String id,

        String planId,

        String planItemId,

        String category,

        String title,

        LocalDate scheduledDate,

        LocalTime scheduledTime,

        String timezoneId,

        Instant scheduledAt,

        Instant expiresAt,

        HealthTaskScheduleStatus status

) {

    public static HealthTaskScheduleResponse from(
            HealthTaskScheduleEntity entity,
            HealthPlanItemEntity planItem
    ) {

        if (!Objects.equals(
                entity.getPlanItemId(),
                planItem.getId()
        )) {

            throw new IllegalArgumentException(
                    "调度任务与健康计划任务不一致"
            );
        }

        return new HealthTaskScheduleResponse(

                entity.getId().toString(),

                planItem.getPlanId().toString(),

                planItem.getId().toString(),

                planItem.getCategory(),

                planItem.getTitle(),

                entity.getScheduledDate(),

                entity.getScheduledTime(),

                entity.getTimezoneId(),

                toInstant(entity.getScheduledAtUtc()),

                toInstant(entity.getExpiresAtUtc()),

                entity.getStatus()
        );
    }


    private static Instant toInstant(LocalDateTime value) {

        return value == null
                ? null
                : value.toInstant(ZoneOffset.UTC);
    }
}