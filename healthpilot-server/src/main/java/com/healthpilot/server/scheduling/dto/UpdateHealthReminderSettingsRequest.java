package com.healthpilot.server.scheduling.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.PositiveOrZero;
import jakarta.validation.constraints.Size;

import java.time.LocalTime;

/**
 * 更新用户健康提醒设置。
 *
 * 采用完整替换语义。
 */
public record UpdateHealthReminderSettingsRequest(

        @NotNull
        Boolean enabled,

        @Size(max = 128)
        String timezoneId,

        LocalTime bodyTime,

        LocalTime mentalTime,

        LocalTime dietTime,

        LocalTime sleepTime,

        LocalTime goalTime,

        @PositiveOrZero
        Long version

) {
}