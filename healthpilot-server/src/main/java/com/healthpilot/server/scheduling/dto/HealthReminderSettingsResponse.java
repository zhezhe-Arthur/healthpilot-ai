package com.healthpilot.server.scheduling.dto;

import com.healthpilot.server.scheduling.entity.HealthReminderSettingsEntity;

import java.time.LocalTime;

public record HealthReminderSettingsResponse(

        boolean enabled,

        // 用户主动设置的时区
        String timezoneId,

        // 系统实际使用的时区
        String effectiveTimezoneId,

        LocalTime bodyTime,

        LocalTime mentalTime,

        LocalTime dietTime,

        LocalTime sleepTime,

        LocalTime goalTime,

        Long version

) {

    public static HealthReminderSettingsResponse from(
            HealthReminderSettingsEntity entity,
            String effectiveTimezoneId
    ) {

        return new HealthReminderSettingsResponse(

                entity.isEnabled(),

                entity.getTimezoneId(),

                effectiveTimezoneId,

                entity.getBodyTime(),

                entity.getMentalTime(),

                entity.getDietTime(),

                entity.getSleepTime(),

                entity.getGoalTime(),

                entity.getVersion()
        );
    }
}